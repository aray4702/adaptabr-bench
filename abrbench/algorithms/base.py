"""Algorithm base class and the guard that enforces the deployment constraints."""

from __future__ import annotations

import math
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable

from abrbench.types import Decision, DownloadProgress, Observation


class ABRAlgorithm(ABC):
    name: str = "base"
    version: str = "0"
    # Seconds between download-progress checks; None: never asked (no
    # request abandonment).
    progress_interval_s: float | None = None
    # True: the algorithm sets the live playback rate itself on every
    # decision (Decision.playback_rate), replacing the player's catch-up.
    controls_rate: bool = False

    def reset(self) -> None:
        """Clear per-session state. Called before every session."""

    @abstractmethod
    def decide(self, obs: Observation) -> Decision: ...

    def on_progress(self, progress: DownloadProgress) -> int | None:
        """Called during a download when ``progress_interval_s`` is set.
        Return a quality to cancel the request and fetch the same segment at
        that quality instead, or None to let it finish."""
        return None

    @property
    def label(self) -> str:
        return f"{self.name}@{self.version}"


@dataclass
class GuardStats:
    decisions: int = 0
    fallbacks: int = 0
    errors: int = 0
    invalid: int = 0
    over_budget: int = 0
    latencies_s: list[float] = field(default_factory=list)


def is_valid(decision: object, obs: Observation) -> bool:
    if not isinstance(decision, Decision):
        return False
    q = decision.quality
    if isinstance(q, bool) or not isinstance(q, int) or not 0 <= q < len(obs.bitrates_bps):
        return False
    rate = decision.playback_rate
    return isinstance(rate, (int, float)) and math.isfinite(rate) and 0.5 <= rate <= 2.0


class GuardedAlgorithm(ABRAlgorithm):
    """Runs a primary algorithm and falls back to a rule-based one when it
    raises, returns an invalid decision, or exceeds its time budget.

    The simulator is synchronous, so "timeout" means the decision took longer
    than the budget and is discarded; a real player would run the fallback in
    parallel instead. Every decision's latency is recorded.
    """

    def __init__(
        self,
        primary: ABRAlgorithm,
        fallback: ABRAlgorithm,
        budget_s: float = 0.05,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.budget_s = budget_s
        self.clock = clock
        self.stats = GuardStats()
        self.name = primary.name
        self.version = primary.version
        self.progress_interval_s = getattr(primary, "progress_interval_s", None)
        self.controls_rate = getattr(primary, "controls_rate", False)

    def reset(self) -> None:
        self.primary.reset()
        self.fallback.reset()
        self.stats = GuardStats()

    def on_progress(self, progress: DownloadProgress) -> int | None:
        try:
            q = self.primary.on_progress(progress)
        except Exception:
            self.stats.errors += 1
            return None
        if isinstance(q, bool) or not isinstance(q, int) or not 0 <= q < len(progress.bitrates_bps):
            return None
        return q

    def decide(self, obs: Observation) -> Decision:
        self.stats.decisions += 1
        start = self.clock()
        try:
            decision = self.primary.decide(obs)
            failed = False
        except Exception:
            decision = None
            failed = True
        elapsed = self.clock() - start
        self.stats.latencies_s.append(elapsed)

        if failed:
            self.stats.errors += 1
        elif not is_valid(decision, obs):
            self.stats.invalid += 1
        elif elapsed > self.budget_s:
            self.stats.over_budget += 1
        else:
            return decision  # type: ignore[return-value]

        self.stats.fallbacks += 1
        return self.fallback.decide(obs)
