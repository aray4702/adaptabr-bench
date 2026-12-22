"""Rate-based ABR: pick the highest bitrate below a safety margin of the
estimated throughput."""

from __future__ import annotations

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.algorithms.estimators import harmonic_mean
from abrbench.types import Decision, Observation


class ThroughputRule(ABRAlgorithm):
    name = "throughput"
    version = "1"

    def __init__(self, window: int = 5, safety: float = 0.9, transfer_time_only: bool = False) -> None:
        self.window = window
        self.safety = safety
        # False: size / (TTFB + transfer), the classic estimate.
        # True: size / transfer time, which ignores TTFB (e.g. CDN misses).
        self.transfer_time_only = transfer_time_only

    def decide(self, obs: Observation) -> Decision:
        recent = obs.history[-self.window :]
        if not recent:
            return Decision(0)
        samples = [
            r.transfer_throughput_bps if self.transfer_time_only else r.total_throughput_bps for r in recent
        ]
        budget = harmonic_mean(samples) * self.safety
        quality = 0
        for q, bitrate in enumerate(obs.bitrates_bps):
            if bitrate <= budget:
                quality = q
        return Decision(quality)
