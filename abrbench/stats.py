"""Confidence intervals by percentile bootstrap.

Algorithms are compared on the same (trace, seed) pairs, so the paired
version bootstraps per-pair differences: trace-to-trace variation cancels and
the interval on "A minus B" is much narrower than comparing two means.
"""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class Interval:
    mean: float
    lo: float
    hi: float
    n: int

    @property
    def excludes_zero(self) -> bool:
        return self.lo > 0 or self.hi < 0


def bootstrap_mean(values: Sequence[float], resamples: int = 2000, alpha: float = 0.05, seed: int = 0) -> Interval:
    vals = list(values)
    if not vals:
        raise ValueError("no values")
    mean = statistics.fmean(vals)
    if len(vals) == 1:
        return Interval(mean, mean, mean, 1)
    rng = random.Random(seed)
    n = len(vals)
    means = sorted(statistics.fmean(rng.choices(vals, k=n)) for _ in range(resamples))
    lo = means[int(alpha / 2 * resamples)]
    hi = means[min(int((1 - alpha / 2) * resamples), resamples - 1)]
    return Interval(mean, lo, hi, n)


def paired_difference(a: Sequence[float], b: Sequence[float], **kwargs) -> Interval:
    """CI of mean(a - b), where a[i] and b[i] come from the same trace and seed."""
    if len(a) != len(b):
        raise ValueError("paired samples differ in length")
    return bootstrap_mean([x - y for x, y in zip(a, b)], **kwargs)
