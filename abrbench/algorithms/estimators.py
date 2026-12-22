"""Throughput estimators shared by the algorithms."""

from __future__ import annotations

from typing import Iterable


def harmonic_mean(values: Iterable[float]) -> float:
    vals = [v for v in values if v > 0]
    if not vals:
        return 0.0
    return len(vals) / sum(1.0 / v for v in vals)


def dashjs_ewma(samples: Iterable[tuple[float, float]],
                fast_half_life_s: float = 3.0, slow_half_life_s: float = 8.0) -> float:
    """dash.js-style throughput estimate: two exponentially weighted moving
    averages (fast and slow half-life), weighted by each sample's download time,
    with zero-bias correction; returns the lower of the two.

    ``samples`` are (throughput_bps, download_time_s), oldest first. Returns 0.0
    when there are no samples.

    Half-lives (3 s and 8 s) and EWMA as the default mode are from dash.js
    Settings.js (development branch). The update and bias-correction formulas
    are from older dash.js ThroughputHistory and have not been checked against
    the current ThroughputController.
    """
    fast = slow = 0.0
    total_weight = 0.0
    for value, weight in samples:
        if value <= 0 or weight <= 0:
            continue
        a_fast = 0.5 ** (weight / fast_half_life_s)
        a_slow = 0.5 ** (weight / slow_half_life_s)
        fast = (1 - a_fast) * value + a_fast * fast
        slow = (1 - a_slow) * value + a_slow * slow
        total_weight += weight
    if total_weight == 0:
        return 0.0
    fast /= 1 - 0.5 ** (total_weight / fast_half_life_s)
    slow /= 1 - 0.5 ** (total_weight / slow_half_life_s)
    return min(fast, slow)
