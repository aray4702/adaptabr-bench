"""dash.js default ABR logic (the "dynamic" hybrid), reimplemented from the
dash.js source (development branch, read 2026-12-21).

* Throughput rule: EWMA throughput estimate x 0.9 (bandwidthSafetyFactor),
  highest level at or below it (ThroughputRule.js).
* BOLA rule: BOLA with dash.js parameters, startup state and the BOLA-O check
  (BolaRule.js; see abrbench/algorithms/bola.py).
* Switching (AbrController._updateDynamicAbrStrategy): start on the throughput
  rule; use BOLA once the buffer reaches hybridSwitchBufferTime (12 s), and go
  back to throughput only when it falls below half of that (6 s). Between 6 and
  12 s the current rule is kept (hysteresis).

* InsufficientBufferRule (on by default; version 2 of this class): caps the
  quality at the level that fits
      average throughput x 0.7 x buffer / segment duration
  (no 0.9 factor: it uses the average, not the "safe", throughput), and picks
  the lowest level when the buffer is empty. It does not act until 2 segments
  have been appended (segmentIgnoreCount; dash.js resets this on seek).
  Formula, gate and the 0.7 / 2 defaults are from InsufficientBufferRule.js and
  Settings.js.
* Combining rules: ABRRulesCollection keeps, within the highest priority level
  present, the request with the lowest bitrate. All rules are assumed to have
  the same priority, so the result is the minimum of the active rule (throughput
  or BOLA) and InsufficientBufferRule. The priority defaults were not checked.

Not modelled: SwitchHistoryRule and AbandonRequestsRule (also on by default).
The simulator cannot abandon a download, so AbandonRequestsRule would have
nothing to act on.
"""

from __future__ import annotations

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.algorithms.bola import BOLA, dashjs_safe_throughput, quality_for_throughput
from abrbench.algorithms.estimators import dashjs_ewma
from abrbench.types import Decision, Observation


class DashThroughputRule(ABRAlgorithm):
    name = "dashjs-throughput"
    version = "1"

    def __init__(self, safety: float = 0.9) -> None:
        self.safety = safety

    def decide(self, obs: Observation) -> Decision:
        return Decision(quality_for_throughput(obs.bitrates_bps, dashjs_safe_throughput(obs, self.safety)))


class InsufficientBufferRule(ABRAlgorithm):
    """dash.js InsufficientBufferRule as a quality cap."""

    name = "dashjs-insufficient-buffer"
    version = "1"

    def __init__(self, throughput_safety_factor: float = 0.7, segment_ignore_count: int = 2) -> None:
        self.safety = throughput_safety_factor
        self.ignore_count = segment_ignore_count

    def cap(self, obs: Observation) -> int | None:
        """Highest quality allowed, or None when the rule does not act."""
        # Segments appended since start. With seeks, this must count from the seek.
        if obs.segment_index < self.ignore_count:
            return None
        if obs.buffer_s <= 0:
            return 0
        samples = [(r.transfer_throughput_bps, r.transfer_time_s) for r in obs.history]
        bitrate = dashjs_ewma(samples) * self.safety * obs.buffer_s / obs.segment_duration_s
        if bitrate <= 0:
            return None
        return quality_for_throughput(obs.bitrates_bps, bitrate)

    def decide(self, obs: Observation) -> Decision:
        cap = self.cap(obs)
        return Decision(len(obs.bitrates_bps) - 1 if cap is None else cap)


class DashDynamic(ABRAlgorithm):
    name = "dashjs-dynamic"

    def __init__(self, hybrid_switch_buffer_s: float = 12.0, insufficient_buffer_rule: bool = True) -> None:
        self.switch_on_s = hybrid_switch_buffer_s
        self.switch_off_s = 0.5 * hybrid_switch_buffer_s
        self.throughput = DashThroughputRule()
        self.bola = BOLA(startup_throughput=True, bola_o=True)
        self.insufficient = InsufficientBufferRule() if insufficient_buffer_rule else None
        # @1: throughput/BOLA switch only. @2: adds InsufficientBufferRule.
        self.version = "2" if insufficient_buffer_rule else "1"
        self.using_bola = False
        self.bola_decisions = 0
        self.capped_decisions = 0

    def reset(self) -> None:
        self.using_bola = False
        self.bola_decisions = 0
        self.capped_decisions = 0

    def decide(self, obs: Observation) -> Decision:
        threshold = self.switch_off_s if self.using_bola else self.switch_on_s
        self.using_bola = obs.buffer_s >= threshold
        if self.using_bola:
            self.bola_decisions += 1
            q = self.bola.decide(obs).quality
        else:
            q = self.throughput.decide(obs).quality
        if self.insufficient is not None:
            cap = self.insufficient.cap(obs)
            if cap is not None and cap < q:
                self.capped_decisions += 1
                q = cap
        return Decision(q)
