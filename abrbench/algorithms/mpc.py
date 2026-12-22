"""RobustMPC: maximise predicted QoE over a short horizon, using a throughput
prediction discounted by the recent maximum prediction error."""

from __future__ import annotations

import itertools

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.algorithms.estimators import harmonic_mean
from abrbench.types import Decision, Observation


class RobustMPC(ABRAlgorithm):
    name = "robust_mpc"
    version = "1"

    def __init__(
        self,
        horizon: int = 5,
        window: int = 5,
        rebuffer_penalty: float | None = None,  # per second; default = top bitrate in Mbps
        smooth_penalty: float = 1.0,  # per Mbps of switch
    ) -> None:
        self.horizon = horizon
        self.window = window
        self.rebuffer_penalty = rebuffer_penalty
        self.smooth_penalty = smooth_penalty
        self.reset()

    def reset(self) -> None:
        self._errors: list[float] = []
        self._last_estimate: float | None = None
        self._last_seen: int | None = None

    def _update_error(self, obs: Observation) -> None:
        if not obs.history:
            return
        latest = obs.history[-1]
        if latest.segment_index == self._last_seen:
            return
        self._last_seen = latest.segment_index
        actual = latest.total_throughput_bps
        if self._last_estimate is not None and actual > 0:
            self._errors.append(abs(self._last_estimate - actual) / actual)
            self._errors = self._errors[-self.window :]

    def decide(self, obs: Observation) -> Decision:
        self._update_error(obs)
        recent = obs.history[-self.window :]
        if not recent:
            return Decision(0)
        estimate = harmonic_mean(r.total_throughput_bps for r in recent)
        self._last_estimate = estimate
        predicted = estimate / (1 + max(self._errors, default=0.0))
        if predicted <= 0:
            return Decision(0)

        steps = self.horizon
        if obs.segments_remaining is not None:
            steps = min(steps, obs.segments_remaining)
        steps = max(steps, 1)

        mbps = [b / 1e6 for b in obs.bitrates_bps]
        rebuf_penalty = self.rebuffer_penalty if self.rebuffer_penalty is not None else mbps[-1]
        n = len(mbps)
        # Download time of each (step, quality) under the predicted throughput.
        dl = [[obs.segment_size(k, q) * 8 / predicted for q in range(n)] for k in range(steps)]
        start_q = obs.last_quality if obs.last_quality is not None else 0

        best_q, best_reward = 0, float("-inf")
        for plan in itertools.product(range(n), repeat=steps):
            buf = obs.buffer_s
            rebuf = 0.0
            bitrate_sum = 0.0
            smooth = 0.0
            prev = start_q
            for k, q in enumerate(plan):
                t = dl[k][q]
                if t > buf:
                    rebuf += t - buf
                    buf = 0.0
                else:
                    buf -= t
                buf += obs.segment_duration_s
                bitrate_sum += mbps[q]
                smooth += abs(mbps[q] - mbps[prev])
                prev = q
            reward = bitrate_sum - rebuf_penalty * rebuf - self.smooth_penalty * smooth
            if reward > best_reward:
                best_reward, best_q = reward, plan[0]
        return Decision(best_q)
