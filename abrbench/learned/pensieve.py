"""Pensieve-style pure learned policy (reinforcement learning).

Modelled on Pensieve (Mao et al., SIGCOMM 2017; details as recalled, to be
checked). The policy maps a state to a probability per quality and is trained
by trial and error in the simulator, with the bench's linear QoE as reward.

Differences from the paper:
* PPO instead of A3C, and plain dense layers instead of 1-D convolutions over
  the histories (simpler and stable at this size);
* state adds the playback mode and, in live, the latency error, so one policy
  covers VOD, live and low-latency live;
* reward includes waiting after joins and seeks, as the bench's QoE does.

At evaluation the policy picks its most likely quality (no sampling).
"""

from __future__ import annotations

import numpy as np

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.learned.nn import MODELS_DIR, MLP, load_policy
from abrbench.types import Decision, Observation, PlaybackMode

HIST = 8
N_Q = 6
MODES = (PlaybackMode.VOD, PlaybackMode.LIVE, PlaybackMode.LL_LIVE)
STATE_DIM = 1 + 1 + HIST + HIST + N_Q + 1 + 3 + 1 + 1
CONV_SLICES = ((2, 2 + HIST), (2 + HIST, 2 + 2 * HIST), (2 + 2 * HIST, 2 + 2 * HIST + N_Q))


def state(obs: Observation) -> np.ndarray:
    n_q = len(obs.bitrates_bps)
    tput = np.zeros(HIST)
    dl = np.zeros(HIST)
    for i, r in enumerate(reversed(obs.history[-HIST:])):
        tput[i] = min(r.total_throughput_bps / 1e6, 50.0) / 10  # Mbps / 10
        dl[i] = min(r.total_time_s, 60.0) / 10
    sizes = np.array([obs.segment_size(0, q) / 1e6 for q in range(n_q)])
    remaining = 1.0 if obs.segments_remaining is None else min(obs.segments_remaining, 48) / 48
    lat_err = 0.0
    if obs.live_latency_s is not None and obs.target_latency_s is not None:
        lat_err = float(np.clip((obs.live_latency_s - obs.target_latency_s) / 10, -3, 3))
    last = (obs.last_quality if obs.last_quality is not None else 0) / max(n_q - 1, 1)
    return np.concatenate([[last, min(obs.buffer_s, 60.0) / 10], tput, dl, sizes, [remaining],
                           [float(obs.mode == m) for m in MODES], [lat_err],
                           [min(len(obs.history), HIST) / HIST]])


def segment_rewards(log, rebuf_penalty: float = 4.3, smooth: float = 1.0) -> list[float]:
    """Per-decision reward in QoE units (one entry per SegmentLog entry): bitrate
    (Mbps) - rebuf_penalty x stall - smooth x |bitrate change|, with the
    waiting after a join or seek (empty buffer, no stall) counted as stall."""
    out, prev = [], None
    for s in log.segments:
        if s.aborted:
            out.append(-rebuf_penalty * s.stall_s)
            continue
        r = s.bitrate_bps / 1e6 - rebuf_penalty * s.stall_s
        if s.buffer_before_s <= 1e-9 and s.stall_s <= 1e-9:
            r -= rebuf_penalty * (s.ttfb_s + s.transfer_time_s)  # startup / seek wait
            prev = None
        if prev is not None and prev[0] == s.video:
            r -= smooth * abs(s.bitrate_bps - prev[1]) / 1e6
        prev = (s.video, s.bitrate_bps)
        out.append(r)
    return out


_CACHE: dict = {}  # path -> MLP or ConvPolicy


class Pensieve(ABRAlgorithm):
    name = "pensieve"
    version = "1"

    def __init__(self, model_path=MODELS_DIR / "pensieve.npz") -> None:
        self.model_path = str(model_path)

    def decide(self, obs: Observation) -> Decision:
        if self.model_path not in _CACHE:
            _CACHE[self.model_path] = load_policy(self.model_path)
        logits = _CACHE[self.model_path](state(obs)[None, :])[0]
        return Decision(int(np.argmax(logits[: len(obs.bitrates_bps)])))
