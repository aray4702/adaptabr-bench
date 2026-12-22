"""Buffer-based ABR.

Two variants:

* ``BBA`` ("bba-pensieve"): the simplified BBA that Pensieve used as a baseline.
  It maps the buffer level linearly onto the quality *index* between a
  reservoir and a cushion, with no memory of the previous choice.
* ``BBA0`` ("bba0"): BBA-0 as published (Huang et al., SIGCOMM 2014). The rate
  map is linear in *bitrate* between R_min and R_max, and the choice has
  hysteresis: it moves up only once the mapped rate reaches the next higher
  bitrate, down only once it falls to the next lower one, and otherwise keeps
  the previous quality.

Defaults for both are Pensieve's 5 s reservoir and 10 s cushion for 4 s
segments; the paper used larger values for a 240 s buffer.
"""

from __future__ import annotations

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.types import Decision, Observation


class BBA(ABRAlgorithm):
    name = "bba-pensieve"
    version = "1"

    def __init__(self, reservoir_s: float = 5.0, cushion_s: float = 10.0) -> None:
        self.reservoir_s = reservoir_s
        self.cushion_s = cushion_s

    def decide(self, obs: Observation) -> Decision:
        top = len(obs.bitrates_bps) - 1
        buf = obs.buffer_s
        if buf < self.reservoir_s:
            return Decision(0)
        if buf >= self.reservoir_s + self.cushion_s:
            return Decision(top)
        return Decision(int(top * (buf - self.reservoir_s) / self.cushion_s))


class BBA0(ABRAlgorithm):
    name = "bba0"
    version = "1"

    def __init__(self, reservoir_s: float = 5.0, cushion_s: float = 10.0) -> None:
        self.reservoir_s = reservoir_s
        self.cushion_s = cushion_s

    def rate_map(self, buffer_s: float, rates) -> float:
        """f(B): linear in bitrate from R_min at the reservoir to R_max at the
        top of the cushion."""
        frac = (buffer_s - self.reservoir_s) / self.cushion_s
        return rates[0] + frac * (rates[-1] - rates[0])

    def decide(self, obs: Observation) -> Decision:
        rates = obs.bitrates_bps
        top = len(rates) - 1
        buf = obs.buffer_s
        if buf <= self.reservoir_s:
            return Decision(0)
        if buf >= self.reservoir_s + self.cushion_s:
            return Decision(top)

        prev = obs.last_quality if obs.last_quality is not None else 0
        f = self.rate_map(buf, rates)
        r_plus = rates[min(prev + 1, top)]
        r_minus = rates[max(prev - 1, 0)]
        if f >= r_plus:
            # Highest bitrate strictly below f(B).
            return Decision(max(i for i, r in enumerate(rates) if r < f))
        if f <= r_minus:
            # Lowest bitrate strictly above f(B).
            return Decision(min(i for i, r in enumerate(rates) if r > f))
        return Decision(prev)
