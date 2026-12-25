"""PIA: control-theoretic ABR (Qin et al., "A Control Theoretic Approach to ABR
Video Streaming: A Fresh Look at PID-based Rate Adaptation", INFOCOM 2017).

The player buffer x_t is the controlled variable and the target buffer x_r the
setpoint. The controller output (eq. 11)

    u_t = Kp (beta x_r - x_t) + Ki * integral_0^t (x_r - x_tau) dtau + 1(x_t - Delta)

is a relative buffer-filling rate (1(.) is the unit step and Delta the chunk
duration: the buffer drains only while it holds a chunk), and the bitrate that
realises it is R_t = C_t / u_t (eq. 5), with C_t the bandwidth estimate. PIA
picks the ladder rate by a regularised least-squares look-ahead (eq. 13): the
next L chunks all at R, the controller re-evaluated on the predicted buffer,

    J(R) = sum_k (u_k R - C)^2 + eta (R - R_prev)^2,

and the R with the smallest J wins (eq. 14). Anti-windup: when u_t <= eps the
highest rate is used and the integral is frozen.

Constants from the paper: x_r = 60 s, L = 5 chunks, eta = 1, beta = 0.2
(setpoint weighting for the initial ramp-up), eps = 1e-10, bandwidth = harmonic
mean of the throughput of the past 20 s. Kp and Ki: the paper gives a region
that works across its settings, Kp in [1e-3, 14e-3] and Ki in [1e-5, 6e-5]
with damping ratio zeta = Kp / (2 sqrt(Ki)) in [0.6, 0.8]; the bench uses
Kp = 8e-3, Ki = 3e-5 (zeta = 0.73), inside that region.

Bench choices (not in the paper): rates in Mbit/s for J (the paper does not
state the unit; eta = 1 weights the two terms equally only in a common unit);
in live modes the target buffer is the target latency minus one segment, at
least 1.5 segments (the paper is VOD-only and 60 s cannot be held 3-12 s
behind the live edge); in low-latency live, playback runs on chunks, so the
drain term is 1 whenever the buffer is not empty (Delta -> 0); the
integral runs on wall time between decisions; with no throughput sample yet,
the lowest quality.
"""

from __future__ import annotations

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.types import Decision, Observation, PlaybackMode


class PIA(ABRAlgorithm):
    name = "pia"
    version = "1"

    def __init__(self, kp: float = 8e-3, ki: float = 3e-5, beta: float = 0.2, target_buffer_s: float = 60.0,
                 horizon: int = 5, eta: float = 1.0, window_s: float = 20.0, eps: float = 1e-10) -> None:
        self.kp, self.ki, self.beta = kp, ki, beta
        self.target_vod = target_buffer_s
        self.horizon, self.eta, self.window_s, self.eps = horizon, eta, window_s, eps
        self.reset()

    def reset(self) -> None:
        self.integral = 0.0  # Ki * integral (x_r - x) dt, in units of u
        self.last_t: float | None = None

    def target(self, obs: Observation) -> float:
        if obs.mode == PlaybackMode.VOD or obs.target_latency_s is None:
            return self.target_vod
        return max(obs.target_latency_s - obs.segment_duration_s, 1.5 * obs.segment_duration_s)

    def bandwidth_bps(self, obs: Observation) -> float:
        """Harmonic mean of per-chunk throughput over the past window (at least the last chunk)."""
        recent = [r for r in obs.history if r.request_time_s + r.total_time_s >= obs.now_s - self.window_s]
        if not recent and obs.history:
            recent = [obs.history[-1]]
        rates = [r.total_throughput_bps for r in recent if r.total_throughput_bps > 0]
        return len(rates) / sum(1 / x for x in rates) if rates else 0.0

    def _u(self, x: float, xr: float, integral: float, delta: float) -> float:
        return self.kp * (self.beta * xr - x) + integral + (1.0 if x >= delta else 0.0)

    def decide(self, obs: Observation) -> Decision:
        rates = obs.bitrates_bps
        c = self.bandwidth_bps(obs)
        if c <= 0:
            return Decision(0)
        xr, x = self.target(obs), obs.buffer_s
        delta = 1e-9 if obs.mode == PlaybackMode.LL_LIVE else obs.segment_duration_s
        dt = 0.0 if self.last_t is None else max(0.0, obs.now_s - self.last_t)
        self.last_t = obs.now_s
        integral = self.integral + self.ki * (xr - x) * dt
        u = self._u(x, xr, integral, delta)
        if u <= self.eps:  # anti-windup: top rate, integral frozen
            return Decision(len(rates) - 1)
        self.integral = integral
        c_m = c / 1e6
        prev = rates[obs.last_quality] / 1e6 if obs.last_quality is not None else None
        best, best_j = 0, float("inf")
        for q, r in enumerate(rates):
            r_m = r / 1e6
            xk, ik, j = x, integral, 0.0
            for k in range(self.horizon):
                uk = self._u(xk, xr, ik, delta)
                j += (uk * r_m - c_m) ** 2
                dl = delta * r_m / c_m  # download time of the next chunk at rate R
                ik += self.ki * (xr - xk) * dl
                xk = max(xk - dl, 0.0) + obs.segment_duration_s
            if prev is not None:
                j += self.eta * (r_m - prev) ** 2
            if j < best_j:
                best, best_j = q, j
        return Decision(best)
