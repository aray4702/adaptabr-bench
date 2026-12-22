"""Bandwidth traces: synthetic dynamic-bandwidth generators and file loaders."""

from __future__ import annotations

import random
from pathlib import Path

from abrbench.sim.network import BandwidthTrace

MBPS = 1e6


def constant(mbps: float, duration_s: float = 300.0) -> BandwidthTrace:
    return BandwidthTrace(f"constant_{mbps:g}mbps", (0.0,), (mbps * MBPS,), duration_s)


def step_drop(
    high_mbps: float = 5.0,
    low_mbps: float = 0.8,
    drop_at_s: float = 60.0,
    recover_at_s: float | None = 120.0,
    duration_s: float = 300.0,
    seed: int | None = None,
) -> BandwidthTrace:
    """Sudden drop (cliff) and optional recovery: tests reaction speed.
    With a seed, levels and timing are drawn around the defaults so each seed
    is a different instance of the same scenario."""
    name = "step_drop"
    if seed is not None:
        rng = random.Random(f"step_drop/{seed}")
        high_mbps = rng.uniform(3.5, 6.5)
        low_mbps = rng.uniform(0.5, 1.2)
        drop_at_s = rng.uniform(30.0, 90.0)
        recover_at_s = drop_at_s + rng.uniform(30.0, 90.0)
        name = f"step_drop_s{seed}"
    times = [0.0, drop_at_s]
    bws = [high_mbps * MBPS, low_mbps * MBPS]
    if recover_at_s is not None:
        times.append(recover_at_s)
        bws.append(high_mbps * MBPS)
    return BandwidthTrace(name, tuple(times), tuple(bws), duration_s)


def oscillation(
    high_mbps: float = 4.0,
    low_mbps: float = 1.2,
    period_s: float = 20.0,
    duration_s: float = 300.0,
    seed: int | None = None,
) -> BandwidthTrace:
    """Square wave between two levels: tests switch frequency.
    With a seed, levels and period are drawn around the defaults."""
    name = "oscillation"
    if seed is not None:
        rng = random.Random(f"oscillation/{seed}")
        high_mbps = rng.uniform(3.0, 5.0)
        low_mbps = rng.uniform(0.8, 1.6)
        period_s = rng.uniform(10.0, 40.0)
        name = f"oscillation_s{seed}"
    times, bws = [], []
    t, high = 0.0, True
    while t < duration_s:
        times.append(t)
        bws.append((high_mbps if high else low_mbps) * MBPS)
        t += period_s / 2
        high = not high
    return BandwidthTrace(name, tuple(times), tuple(bws), duration_s)


def markov(
    levels_mbps: tuple[float, ...] = (0.5, 1.0, 2.0, 3.0, 5.0),
    mean_dwell_s: float = 6.0,
    duration_s: float = 300.0,
    seed: int = 0,
) -> BandwidthTrace:
    """Random state switching between neighbouring levels: cellular-like noise."""
    rng = random.Random(f"markov/{seed}")
    times, bws = [], []
    t = 0.0
    state = rng.randrange(len(levels_mbps))
    while t < duration_s:
        times.append(t)
        bws.append(levels_mbps[state] * MBPS)
        t += max(0.5, rng.expovariate(1 / mean_dwell_s))
        state = min(max(state + rng.choice((-1, 1)), 0), len(levels_mbps) - 1)
    return BandwidthTrace(f"markov_s{seed}", tuple(times), tuple(bws), duration_s)


def load_ghent_4g(path: str | Path, scale: float = 1.0) -> BandwidthTrace:
    """Ghent 4G/LTE logs (van der Hooft et al.): per line, column 5 is bytes
    received and column 6 the milliseconds since the previous line. `scale`
    multiplies every bandwidth sample, keeping the trace's shape and outages."""
    path = Path(path)
    times, bws = [], []
    t = 0.0
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) < 6:
            continue
        nbytes, ms = int(parts[4]), int(parts[5])
        if ms <= 0:
            continue
        times.append(t)
        bws.append(nbytes * 8 / (ms / 1000) * scale)
        t += ms / 1000
    if not times:
        raise ValueError(f"no samples in {path}")
    return BandwidthTrace(path.stem.removeprefix("report_"), tuple(times), tuple(bws), t)


def ghent_4g_traces(directory: str | Path = "data/belgium_4g/raw", scale: float = 0.1) -> list[BandwidthTrace]:
    return [load_ghent_4g(p, scale) for p in sorted(Path(directory).glob("report_*.log"))]


def load_pensieve_trace(path: str | Path) -> BandwidthTrace:
    """Pensieve/FCC/HSDPA format: one "<time_s> <bandwidth_mbps>" pair per line."""
    path = Path(path)
    times, bws = [], []
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        times.append(float(parts[0]))
        bws.append(float(parts[1]) * MBPS)
    if not times:
        raise ValueError(f"no samples in {path}")
    t0 = times[0]
    times = [t - t0 for t in times]
    step = times[-1] - times[-2] if len(times) > 1 else 1.0
    return BandwidthTrace(path.stem, tuple(times), tuple(bws), times[-1] + step)
