"""dash.js's low-latency ABR rules, reimplemented from dash.js v5.3.0.

dash.js ships two rules for low-latency live that are off by default and
"tested as standalone rules meaning the other rules should be deactivated"
(Settings.js). Each is modelled alone here, with dash.js's default catch-up
(L2A) or LoL+'s own playback-rate control (LoL+).

L2A-LL (Karagkioules et al., MMSys 2020; L2ARule.js): online convex
optimisation over a probability vector w on the ladder.
* Startup: the level fitting the safe throughput (EWMA x 0.9); steady once a
  segment has been appended and the buffer reaches B_target = 1.5 s. Then
  Q = VL and prev_w is the one-hot vector of the current level.
* Steady, per segment, with c = last segment's throughput (kbit/s, at least
  1), rate = playback rate, V = segment duration, horizon 4,
  VL = 4^0.99, alpha = max(4, VL * 2), REACT = 2:
  w_i = prev_w_i + sign * V / (2 alpha) * (Q + VL) * rate * b_i[kbit/s] / c,
  where sign turns -1 at the first level whose rate * bitrate exceeds c and
  stays -1 for the levels above; w is projected onto the simplex;
  Q = max(0, Q - V + V * rate * (b.w + b.(w - prev_w)) / c) with b in bit/s
  over c in kbit/s (a unit mismatch kept as dash.js has it); the level whose
  bitrate is closest to b.w is chosen; an up-switch is limited to one step
  only if the next bitrate in bit/s is <= c in kbit/s (as in dash.js, so in
  practice never); if the chosen bitrate in kbit/s >= c, Q = REACT * max(VL, Q).
* A seek returns to startup.

LoL+ (Bentaleb et al., IEEE TMM 2022; LoLpRule.js, LearningAbrController.js,
LoLpWeightSelector.js, LoLpQoEEvaluator.js): a self-organising map with one
neuron per level, state (throughput, latency, rebuffer, switch).
* Neurons start at (b_i / |b|, 0, 0, 0); weights start at a k-means++ centre
  of random data (dash.js uses Math.random; seeded per session here).
* Per decision, with T = safe throughput (bit/s), buffer B, latency L:
  if B - b_cur * d / T < 0.3 s, the highest level below the current one and
  below T is taken (stall guard). Otherwise the dynamic weight selector tries
  all 625 weight vectors over {0.2,...,1}^4 with every neuron, scoring a
  one-segment QoE (bitrate reward d * b, rebuffer penalty max_kbps *
  rebuffer / w_buffer, latency penalty on the neuron's latency / w_latency,
  speed penalty min_kbps * |1 - rate|) under the constraints next buffer >=
  0.3 s and L <= 1.5 s + |L - previous L|; dash.js creates the selector
  anew for every decision, so previous L is 0 and only the buffer constraint
  binds. The best vector becomes the distance weights.
* The winner is the neuron closest (weighted distance) to (T / |b|, 0, 0, 0);
  levels above T - 10 kbit/s or with a next buffer below 0.3 s get throughput
  weight 100 (except the lowest). The current neuron and the winner, with
  their neighbourhoods (Gaussian, sigma 0.1), move toward the observed state
  and toward (T, 0, 0, switch) with learning rate 0.01.
* Playback rate (CatchupController, LoL+ mode): below playbackBufferMin
  (0.5 s) slow down by a sigmoid of the buffer deficit; otherwise, outside a
  2% dead zone around the target latency, the default sigmoid of the latency
  error. Bounded to 1 +/- 0.1 (the bench's catch-up bound, not dash.js's).

Not modelled: SwitchHistoryRule and DroppedFramesRule, which dash.js's
low-latency samples leave on; audio.
"""

from __future__ import annotations

import math
import random

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.algorithms.bola import dashjs_safe_throughput, dashjs_samples, quality_for_throughput
from abrbench.types import Decision, Observation, PlaybackMode, UserEventType

HORIZON = 4
VL = HORIZON ** 0.99
REACT = 2.0
B_TARGET_S = 1.5


def euclidean_projection(arr: list[float]) -> list[float]:
    """dash.js L2ARule.euclideanProjection: projection onto the probability simplex."""
    m = len(arr)
    s = sorted(arr, reverse=True)
    tmpsum, tmax, found = 0.0, 0.0, False
    for ii in range(m - 1):
        tmpsum += s[ii]
        tmax = (tmpsum - 1) / (ii + 1)
        if tmax >= s[ii + 1]:
            found = True
            break
    if not found:
        tmax = (tmpsum + s[m - 1] - 1) / m
    return [max(a - tmax, 0.0) for a in arr]


class L2A(ABRAlgorithm):
    name = "dashjs-l2a"
    version = "1"

    def reset(self) -> None:
        self.steady = False
        self.w: list[float] = []
        self.prev_w: list[float] = []
        self.q_lagrange = 0.0
        self.current = 0

    def decide(self, obs: Observation) -> Decision:
        if any(e.type == UserEventType.SEEK for e in obs.user_events):
            self.steady = False
        rates = obs.bitrates_bps
        if not self.steady:
            safe = dashjs_safe_throughput(obs)
            if safe <= 0:
                return Decision(self.current)
            self.current = quality_for_throughput(rates, safe)
            if obs.history and obs.buffer_s >= B_TARGET_S:
                self.steady = True
                self.q_lagrange = VL
                self.prev_w = [1.0 if i == self.current else 0.0 for i in range(len(rates))]
            return Decision(self.current)
        samples = dashjs_samples(obs)
        last_kbps = max(samples[-1][0] / 1000.0 if samples else 1.0, 1.0)
        v = obs.segment_duration_s
        rate = obs.playback_rate
        alpha = max(HORIZON, VL * math.sqrt(HORIZON))
        sign = 1.0
        w = []
        for i, b in enumerate(rates):
            if rate * b / 1000.0 > last_kbps:
                sign = -1.0
            w.append(self.prev_w[i] + sign * (v / (2 * alpha)) * ((self.q_lagrange + VL) * (rate * b / 1000.0 / last_kbps)))
        w = euclidean_projection(w)
        diff = [a - b for a, b in zip(w, self.prev_w)]
        self.prev_w = list(w)
        dot = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
        self.q_lagrange = max(0.0, self.q_lagrange - v + v * rate * ((dot(rates, self.prev_w) + dot(rates, diff)) / last_kbps))
        est = dot(w, rates)
        temp = [abs(b - est) for b in rates]
        sel = temp.index(min(temp))
        if sel > self.current and rates[self.current + 1] <= last_kbps:
            sel = self.current + 1
        if rates[sel] / 1000.0 >= last_kbps:
            self.q_lagrange = REACT * max(VL, self.q_lagrange)
        self.current = sel
        return Decision(sel)


# ---- LoL+ ------------------------------------------------------------------------
DWS_TARGET_LATENCY = 1.5
DWS_BUFFER_MIN = 0.3
THROUGHPUT_DELTA = 10000.0
VALUES = (0.2, 0.4, 0.6, 0.8, 1.0)
WEIGHT_OPTIONS = [(a, b, c, d) for a in VALUES for b in VALUES for c in VALUES for d in VALUES]


def _distance(a, b, w) -> float:
    s = sum(wi * (x - y) ** 2 for x, y, wi in zip(a, b, w))
    return math.copysign(math.sqrt(abs(s)), s if s != 0 else 1.0)


class LoLP(ABRAlgorithm):
    name = "dashjs-lolp"
    version = "1"
    controls_rate = True  # LoL+ sets the playback rate itself

    def __init__(self, rate_bound: float = 0.1, playback_buffer_min_s: float = 0.5, seed: int = 0) -> None:
        self.rate_bound = rate_bound
        self.buffer_min = playback_buffer_min_s
        self.seed = seed
        self.reset()

    def reset(self) -> None:
        self.neurons: list[dict] | None = None
        self.weights: list[float] | None = None
        self.rng = random.Random(f"lolp/{self.seed}")
        self.current = 0

    # -- SOM helpers
    def _setup(self, rates) -> None:
        self.norm = math.sqrt(sum(b * b for b in rates))
        self.min_bitrate = min(rates)
        self.neurons = [{"b": b, "s": [b / self.norm, 0.0, 0.0, 0.0]} for b in rates]
        self.sorted_centers = self._kmeans_pp_centers()

    def _max_throughput(self) -> float:
        return max((n["s"][0] for n in self.neurons), default=0.0)

    def _kmeans_pp_centers(self) -> list[list[float]]:
        n = len(self.neurons)
        mx = self._max_throughput()
        data = [[self.rng.random() * mx, self.rng.random(), self.rng.random(), self.rng.random()] for _ in range(n * n)]
        ones = [1, 1, 1, 1]
        centers = [data[0]]
        for _ in range(1, n):
            nxt, maxd = None, None
            for p in data:
                mind = min(_distance(p, c, ones) for c in centers)
                if maxd is None or mind > maxd:
                    nxt, maxd = p, mind
            centers.append(nxt)
        tot = [sum(_distance(c, o, ones) for j, o in enumerate(centers) if j != i) for i, c in enumerate(centers)]
        least = tot.index(max(tot))
        out = [centers.pop(least)]
        while centers:
            d = [_distance(out[0], c, ones) for c in centers]
            out.append(centers.pop(d.index(min(d))))
        return out

    def _update(self, winner: dict, x: list[float]) -> None:
        for n in self.neurons:
            d = _distance(n["s"], winner["s"], [1, 1, 1, 1])
            h = math.exp(-(d ** 2) / (2 * 0.1 ** 2))
            n["s"] = [s + (xi - s) * 0.01 * h for s, xi in zip(n["s"], x)]

    @staticmethod
    def _next_buffer(buf: float, dl: float, d: float) -> float:
        return buf - d if dl > d else buf + d - dl

    def _single_qoe(self, bitrate, rebuffer, latency, rate, d, max_kbps, min_kbps) -> float:
        lat_pen = min_kbps * 0.05 if latency <= 1.1 else max_kbps * 0.1
        return d * bitrate - max_kbps * rebuffer - lat_pen * latency - min_kbps * abs(1 - rate)

    def _find_weights(self, latency, buf, thr, rate, d):
        max_kbps, min_kbps = max(n["b"] for n in self.neurons) / 1000, min(n["b"] for n in self.neurons) / 1000
        delta_latency = abs(latency - 0.0)  # dash.js builds a new selector per decision
        best, win = None, None
        for n in self.neurons:
            dl = n["b"] * d / thr
            nb = self._next_buffer(buf, dl, d)
            rebuf = max(0.00001, dl - nb)
            ok = not (latency > DWS_TARGET_LATENCY + delta_latency) and nb >= DWS_BUFFER_MIN
            lat = n["s"][1]
            for wv in WEIGHT_OPTIONS:
                q = self._single_qoe(n["b"], rebuf / wv[2], lat / wv[1], rate, d, max_kbps, min_kbps)
                if (best is None or q > best) and ok:
                    best, win = q, wv
        return list(win) if win is not None else None

    def _rate(self, obs: Observation) -> float:
        if obs.mode == PlaybackMode.VOD or obs.live_latency_s is None or obs.target_latency_s is None:
            return 1.0
        cpr = self.rate_bound
        if obs.buffer_s < self.buffer_min:
            s = (cpr * 2) / (1 + math.exp(-(obs.buffer_s - self.buffer_min) * 5))
            return (1 - cpr) + s
        delta = obs.live_latency_s - obs.target_latency_s
        if abs(delta) <= 0.02 * obs.target_latency_s:
            return 1.0
        return (1 - cpr) + (cpr * 2) / (1 + math.exp(-delta * 5))

    def decide(self, obs: Observation) -> Decision:
        rates = obs.bitrates_bps
        rate = self._rate(obs)
        thr = dashjs_safe_throughput(obs)
        if obs.last_quality is not None:
            self.current = obs.last_quality
        if thr <= 0:
            return Decision(self.current, rate)
        if self.neurons is None:
            self._setup(rates)
        d = obs.segment_duration_s
        latency = obs.live_latency_s or 0.0
        buf = obs.buffer_s
        thr_n = thr / self.norm
        if thr_n > 1:
            thr_n = self._max_throughput()
        lat_n = latency / 100.0
        cur = self.neurons[self.current]
        dl = cur["b"] * d / thr
        rebuffer = max(0.0, dl - buf)
        if buf - dl < DWS_BUFFER_MIN:
            q, best = self.current, 0.0
            for i, n in enumerate(self.neurons):
                if cur["b"] > n["b"] > best and thr > n["b"]:
                    q, best = i, n["b"]
            return Decision(q, rate)
        if self.weights is None:
            self.weights = list(self.sorted_centers[-1])
        wv = self._find_weights(latency, buf, thr, obs.playback_rate, d)
        if wv is not None:
            self.weights = wv
        min_d, win_i = None, 0
        for i, n in enumerate(self.neurons):
            dw = list(self.weights)
            nb = self._next_buffer(buf, n["b"] * d / thr, d)
            if (n["b"] > thr - THROUGHPUT_DELTA or nb < DWS_BUFFER_MIN) and n["b"] != self.min_bitrate:
                dw[0] = 100.0
            dist = _distance(n["s"], [thr_n, 0.0, 0.0, 0.0], dw)
            if min_d is None or dist < min_d:
                min_d, win_i = dist, i
        win = self.neurons[win_i]
        switch = abs(cur["b"] - win["b"]) / self.norm
        self._update(cur, [thr_n, lat_n, rebuffer, switch])
        self._update(win, [thr_n, 0.0, 0.0, switch])
        self.current = win_i
        return Decision(win_i, rate)
