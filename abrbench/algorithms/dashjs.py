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

Not modelled: the other rules dash.js runs by default (InsufficientBufferRule,
SwitchHistoryRule, AbandonRequestsRule) and how ABRRulesCollection merges rule
outputs. The simulator cannot abandon a download, so AbandonRequestsRule would
have nothing to act on.
"""

from __future__ import annotations

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.algorithms.bola import BOLA, dashjs_safe_throughput, quality_for_throughput
from abrbench.types import Decision, Observation


class DashThroughputRule(ABRAlgorithm):
    name = "dashjs-throughput"
    version = "1"

    def __init__(self, safety: float = 0.9) -> None:
        self.safety = safety

    def decide(self, obs: Observation) -> Decision:
        return Decision(quality_for_throughput(obs.bitrates_bps, dashjs_safe_throughput(obs, self.safety)))


class DashDynamic(ABRAlgorithm):
    name = "dashjs-dynamic"
    version = "1"

    def __init__(self, hybrid_switch_buffer_s: float = 12.0) -> None:
        self.switch_on_s = hybrid_switch_buffer_s
        self.switch_off_s = 0.5 * hybrid_switch_buffer_s
        self.throughput = DashThroughputRule()
        self.bola = BOLA(startup_throughput=True, bola_o=True)
        self.using_bola = False
        self.bola_decisions = 0

    def reset(self) -> None:
        self.using_bola = False
        self.bola_decisions = 0

    def decide(self, obs: Observation) -> Decision:
        threshold = self.switch_off_s if self.using_bola else self.switch_on_s
        self.using_bola = obs.buffer_s >= threshold
        if self.using_bola:
            self.bola_decisions += 1
            return self.bola.decide(obs)
        return self.throughput.decide(obs)
