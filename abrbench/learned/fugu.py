"""Fugu-style hybrid: a learned download-time predictor feeding an MPC planner.

Modelled on Fugu from the Puffer project (Yan et al., NSDI 2020; details as
recalled, to be checked). The learned part predicts, for a segment of a given
size, a probability distribution over download time (21 bins), from the last 8
downloads. The rule part is a 5-segment MPC that maximises *expected* QoE
over that distribution by dynamic programming over buffer levels.

Differences from Fugu, by design or for lack of data:
* one predictor for every lookahead step (Fugu trains one per step);
* inputs are what our Observation exposes (sizes, first-byte and transfer
  times, protocol-free); Fugu also used TCP statistics (cwnd, RTT, delivery
  rate) that a browser player cannot see;
* trained on simulated sessions, not on real deployment logs.

Version 2 adds a floor on each predicted download time: no faster than
a fraction (0.5) of size / harmonic-mean throughput of the last 5 downloads.
Probability the network puts below the floor is moved to the floor's bin.
Outside its training data the predictor can expect a few seconds for a
segment that the recent throughput says will take a minute (GEO satellite
links); version 1 has no floor.

Version 3 computes that throughput chunk-aware: each past download counts
first-byte time plus the time bytes were actually flowing, leaving out the
idle gaps of chunked (low-latency) delivery, where whole-segment throughput
reads low and the version 2 floor is too cautious. For whole-segment
delivery the two are identical.

Version 4 raises the fraction from 0.5 to 0.9. The fraction was chosen on
validation instances (validation seeds of every test-matrix case; see
abrbench.learned.floor_validation), not on the test matrix: 0.9 tied 1.0
for the best validation score and is the smaller of the two.
"""

from __future__ import annotations

import numpy as np

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.learned.nn import MODELS_DIR, MLP, softmax
from abrbench.types import Decision, Observation, PlaybackMode

HIST = 8
HORIZON = 5  # lookahead steps; per-step models take the step as a one-hot input
MODES = (PlaybackMode.VOD, PlaybackMode.LIVE, PlaybackMode.LL_LIVE)
# Download-time bins (s). The last bin is open-ended.
EDGES = np.array([0, .1, .2, .3, .5, .75, 1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12.5, 15, 20, 30, 45, 60, np.inf])
CENTRES = np.append((EDGES[:-2] + EDGES[1:-1]) / 2, 90.0)
N_BINS = len(CENTRES)


def time_bin(t: float) -> int:
    return int(np.searchsorted(EDGES, t, side="right") - 1)


def _busy_throughput_bps(r) -> float:
    """Size over first-byte time plus active transfer time: total throughput
    without chunked delivery's idle gaps."""
    active = r.active_transfer_time_s if r.active_transfer_time_s is not None else r.transfer_time_s
    return r.size_bytes * 8 / max(r.ttfb_s + active, 1e-9)


def _harmonic_bps(obs: Observation, n: int = 5, chunk_aware: bool = False) -> float:
    rate = _busy_throughput_bps if chunk_aware else (lambda r: r.total_throughput_bps)
    recent = [x for x in (rate(r) for r in obs.history[-n:]) if x > 0]
    if not recent:
        return 1e6
    return len(recent) / sum(1 / x for x in recent)


def history_features(obs: Observation) -> np.ndarray:
    """Per past download (most recent first, zero-padded): size (MB), total
    time, first-byte time, log active throughput; then history length, mode,
    segment duration."""
    rows = np.zeros((HIST, 4))
    for i, r in enumerate(reversed(obs.history[-HIST:])):
        rows[i] = (r.size_bytes / 1e6, min(r.total_time_s, 90.0), min(r.ttfb_s, 10.0),
                   np.log1p(r.active_throughput_bps / 1e6))
    extra = [min(len(obs.history), HIST) / HIST, *[float(obs.mode == m) for m in MODES], obs.segment_duration_s / 4]
    return np.concatenate([rows.ravel(), extra])


def predictor_inputs(hist: np.ndarray, sizes_bytes: np.ndarray, harmonic_bps: float) -> np.ndarray:
    """One row per candidate size: history features + size (MB) + a naive
    log download time (size / harmonic-mean throughput)."""
    sizes = np.asarray(sizes_bytes, dtype=np.float64).ravel()
    naive = np.log1p(sizes * 8 / max(harmonic_bps, 1.0))
    return np.column_stack([np.repeat(hist[None, :], len(sizes), axis=0), sizes / 1e6, naive])


def plan(p: np.ndarray, mbps: np.ndarray, buffer_s: float, last_q: int, dur: float,
         rebuf_penalty: float, smooth_penalty: float, step: float = 0.25, bmax: float = 60.0) -> int:
    """Expected-QoE MPC. p[k, a, j]: probability that step k at quality a takes
    CENTRES[j] seconds. Returns the best first quality."""
    horizon, n_q, _ = p.shape
    bmax = max(bmax, buffer_s + dur)
    grid = np.arange(0.0, bmax + step / 2, step)
    switch = np.abs(mbps[None, :] - mbps[:, None])  # [last, a]
    value = np.zeros((len(grid), n_q))  # value after the horizon: 0

    def q_values(b: np.ndarray, k: int, value: np.ndarray) -> np.ndarray:
        stall = np.maximum(CENTRES[None, :] - b[:, None], 0.0)  # [b, j]
        nxt = np.minimum(np.maximum(b[:, None] - CENTRES[None, :], 0.0) + dur, bmax)
        idx = np.rint(nxt / step).astype(int)  # [b, j]
        future = np.einsum("bja,aj->ba", value[idx], p[k])
        return mbps[None, :] - rebuf_penalty * (stall @ p[k].T) + future  # [b, a]

    for k in range(horizon - 1, 0, -1):
        qa = q_values(grid, k, value)  # [b, a]
        value = (qa[:, None, :] - smooth_penalty * switch[None, :, :]).max(axis=2)  # [b, last]
    q0 = q_values(np.array([buffer_s]), 0, value)[0] - smooth_penalty * switch[last_q]
    return int(np.argmax(q0))


MIN_FRACTION = 0.9  # version 4: chosen on validation instances (floor_validation)
V3_FRACTION = 0.5   # versions 2 and 3: fixed in advance


def floor_distribution(p: np.ndarray, naive_s: np.ndarray, fraction: float) -> np.ndarray:
    """p[r, j]: predicted distribution per row; naive_s[r]: size / harmonic
    throughput. Mass on bins whose centre is below fraction * naive_s[r] moves
    to the bin containing that floor."""
    floor = fraction * np.asarray(naive_s, dtype=np.float64).ravel()
    fb = np.clip(np.searchsorted(EDGES, floor, side="right") - 1, 0, N_BINS - 1)  # [r]
    below = CENTRES[None, :] < floor[:, None]  # [r, j]
    out = np.where(below, 0.0, p)
    out[np.arange(len(p)), fb] += (p * below).sum(axis=1)
    return out


_MODEL_CACHE: dict[str, MLP] = {}


def _model(path) -> MLP:
    key = str(path)
    if key not in _MODEL_CACHE:
        _MODEL_CACHE[key] = MLP.load(path)
    return _MODEL_CACHE[key]


class FuguLite(ABRAlgorithm):
    name = "fugu_lite"
    version = "1"

    def __init__(self, model_path=MODELS_DIR / "fugu_lite.npz", horizon: int = 5,
                 rebuffer_penalty: float | None = None, smooth_penalty: float = 1.0,
                 per_step: bool = False, hedge: bool = False, hedge_window: int = 5,
                 label: str | None = None, min_fraction: float | None = MIN_FRACTION,
                 chunk_aware_floor: bool = True) -> None:
        """per_step: the model also takes the lookahead step (one-hot, HORIZON
        values), like Fugu's separate predictor per step. hedge: decide with
        RobustMPC whenever, over the last `hedge_window` downloads, the learned
        prediction was further from the actual download time (in log terms)
        than the harmonic-mean estimate. min_fraction: floor on each predicted
        download time as a fraction of size / harmonic throughput (version 2);
        None gives version 1, without the floor. chunk_aware_floor: compute
        that throughput without chunked delivery's idle gaps (version 3)."""
        self.model_path = model_path
        self.min_fraction = min_fraction
        self.chunk_aware_floor = chunk_aware_floor
        if min_fraction is None:
            self.version = "1"
        elif not chunk_aware_floor:
            self.version = "2" if min_fraction == V3_FRACTION else f"2-f{min_fraction:g}"
        elif min_fraction == V3_FRACTION:
            self.version = "3"
        elif min_fraction == MIN_FRACTION:
            self.version = "4"
        else:
            self.version = f"3-f{min_fraction:g}"
        self.horizon = horizon
        self.rebuffer_penalty = rebuffer_penalty
        self.smooth_penalty = smooth_penalty
        self.per_step = per_step
        self.hedge = hedge
        self.hedge_window = hedge_window
        if label:
            self.name = label
        self.reset()

    def reset(self) -> None:
        self._pending = None  # (segment index, learned expected time, harmonic estimate)
        self._errors: list[tuple[float, float]] = []
        self.hedged_decisions = 0
        if self.hedge:
            from abrbench.algorithms import RobustMPC
            self._fallback = RobustMPC()
            self._fallback.reset()

    def predict(self, obs: Observation, sizes_bytes: np.ndarray) -> np.ndarray:
        """sizes_bytes: [steps, qualities]. Returns [steps * qualities, N_BINS]."""
        sizes_bytes = np.atleast_2d(sizes_bytes)
        x = predictor_inputs(history_features(obs), sizes_bytes, _harmonic_bps(obs))
        if self.per_step:
            steps, n_q = sizes_bytes.shape
            onehot = np.zeros((steps * n_q, HORIZON))
            onehot[np.arange(steps * n_q), np.minimum(np.repeat(np.arange(steps), n_q), HORIZON - 1)] = 1.0
            x = np.hstack([x, onehot])
        p = softmax(_model(self.model_path)(x))
        if self.min_fraction is not None:
            floor_bps = _harmonic_bps(obs, chunk_aware=self.chunk_aware_floor)
            p = floor_distribution(p, sizes_bytes.ravel() * 8 / floor_bps, self.min_fraction)
        return p

    def _score_last(self, obs: Observation) -> None:
        if self._pending is None or not obs.history:
            return
        idx, learned, naive = self._pending
        last = obs.history[-1]
        if last.segment_index == idx and last.total_time_s > 0:
            actual = last.total_time_s
            self._errors.append((abs(np.log(learned / actual)), abs(np.log(naive / actual))))
            self._errors = self._errors[-self.hedge_window:]
        self._pending = None

    def decide(self, obs: Observation) -> Decision:
        if self.hedge:
            self._score_last(obs)
            fb = self._fallback.decide(obs)  # keep its state current
        if not obs.history:
            return Decision(0)
        steps = self.horizon if obs.segments_remaining is None else min(self.horizon, obs.segments_remaining)
        steps = max(steps, 1)
        n_q = len(obs.bitrates_bps)
        sizes = np.array([[obs.segment_size(k, q) for q in range(n_q)] for k in range(steps)])
        p = self.predict(obs, sizes).reshape(steps, n_q, N_BINS)
        mbps = np.array(obs.bitrates_bps) / 1e6
        pen = self.rebuffer_penalty if self.rebuffer_penalty is not None else mbps[-1]
        last = obs.last_quality if obs.last_quality is not None else 0
        q = plan(p, mbps, obs.buffer_s, last, obs.segment_duration_s, pen, self.smooth_penalty)
        if self.hedge:
            learned = max(float(p[0, q] @ CENTRES), 1e-3)
            naive = max(sizes[0, q] * 8 / _harmonic_bps(obs), 1e-3)
            self._pending = (obs.segment_index, learned, naive)
            if len(self._errors) >= 3:
                le = sum(e[0] for e in self._errors) / len(self._errors)
                ne = sum(e[1] for e in self._errors) / len(self._errors)
                if le > ne:
                    self.hedged_decisions += 1
                    q = fb.quality  # score the predictors on the quality actually fetched
                    self._pending = (obs.segment_index, max(float(p[0, q] @ CENTRES), 1e-3),
                                     max(sizes[0, q] * 8 / _harmonic_bps(obs), 1e-3))
        return Decision(q)
