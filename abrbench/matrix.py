"""Run the reduced test matrix (abrbench/scenarios.py) at the chunk level.

    .venv/bin/python -m abrbench.matrix [--seeds 3] [--modes vod,live,ll_live]
                                        [--parts core,cdn,protocol] [--workers N]
                                        [--out results/matrix.csv]
                                        [--transport calibrated|legacy] [--no-report]

--transport legacy runs the simulator 0.2.0 transport model (see
abrbench/sim/transport.py); its rows are labelled 0.2.0.

Every case runs every algorithm on the same seeded instances (same trace,
content, events, CDN draws), so comparisons are paired. Writes a CSV and
builds the matrix report (abrbench/matrix_report.py).
"""

from __future__ import annotations

import argparse
import csv
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from abrbench import SIM_VERSION
from abrbench.algorithms import (BBA, BBA0, BOLA, L2A, PIA, DashDynamic, ExoPlayer, GuardedAlgorithm, HlsJs,
                                 LoLP, RobustMPC, Shaka, ThroughputRule)
from abrbench.learned.fugu import FuguLite
from abrbench.learned.pensieve import Pensieve
from abrbench.scenarios import BEHAVIOURS, NETWORKS, Case, cdn_for, matrix_cases, protocol_for
from abrbench.sim.metrics import compute_metrics
from abrbench.sim import transport
from abrbench.sim.player import default_config, run_session
from abrbench.types import PlaybackMode

MODES = {"vod": PlaybackMode.VOD, "live": PlaybackMode.LIVE, "ll_live": PlaybackMode.LL_LIVE}


def algorithms():
    """Fixed order (it is also the chart colour order)."""
    return [
        GuardedAlgorithm(ThroughputRule(), BBA()),
        GuardedAlgorithm(BBA(), BBA()),
        GuardedAlgorithm(RobustMPC(), BBA(), budget_s=1.0),
        GuardedAlgorithm(BBA0(), BBA()),
        GuardedAlgorithm(BOLA(), BBA()),
        GuardedAlgorithm(DashDynamic(), BBA()),
        GuardedAlgorithm(HlsJs(), BBA()),
        GuardedAlgorithm(Shaka(), BBA()),
        GuardedAlgorithm(ExoPlayer(), BBA()),
        GuardedAlgorithm(PIA(), BBA()),
        GuardedAlgorithm(L2A(), BBA()),
        GuardedAlgorithm(LoLP(), BBA(), budget_s=1.0),
        GuardedAlgorithm(FuguLite(), BBA(), budget_s=1.0),
        GuardedAlgorithm(Pensieve(), BBA()),
    ]


def run_instance(args: tuple[Case, int]) -> list[dict]:
    case, seed = args
    content, events, overrides = BEHAVIOURS[(case.mode, case.behaviour)].build(seed)
    network = NETWORKS[case.network].build(seed)
    config = default_config(case.mode, content.videos[0].segment_duration_s, **overrides)
    rows = []
    for algo in algorithms():
        log = run_session(algo, content, network, cdn=cdn_for(case.cdn), protocol=protocol_for(case.protocol),
                          config=config, events=events, seed=seed)
        m = compute_metrics(log)
        lat = sorted(algo.stats.latencies_s)
        rows.append({
            "sim_version": SIM_VERSION if transport.active() == "calibrated" else "0.2.0",
            "part": case.part,
            "mode": case.mode.value,
            "behaviour": case.behaviour,
            "network": case.network,
            "network_category": NETWORKS[case.network].category,
            "cdn": case.cdn,
            "protocol": case.protocol,
            "seed": seed,
            "trace_id": network.trace.name,
            "algorithm": algo.label,
            **m.as_dict(),
            "fallbacks": algo.stats.fallbacks,
            "decision_p50_ms": lat[len(lat) // 2] * 1000 if lat else 0.0,
        })
    return rows


def _init_worker(model: str) -> None:
    transport._active = model


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--modes", default="vod,live,ll_live")
    parser.add_argument("--parts", default="core,cdn,protocol")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--out", default="results/matrix.csv")
    parser.add_argument("--transport", choices=sorted(transport.MODELS), default="calibrated")
    parser.add_argument("--no-report", action="store_true")
    args = parser.parse_args()

    modes = tuple(MODES[m] for m in args.modes.split(","))
    parts = set(args.parts.split(","))
    cases = [c for c in matrix_cases(modes) if c.part in parts]
    jobs = [(c, s) for c in cases for s in range(args.seeds)]
    print(f"{len(cases)} cases x {args.seeds} seeds = {len(jobs)} instances x {len(algorithms())} algorithms")
    t0 = time.time()
    rows: list[dict] = []
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker,
                             initargs=(args.transport,)) as pool:
        for k, r in enumerate(pool.map(run_instance, jobs, chunksize=8)):
            rows.extend(r)
            if (k + 1) % 500 == 0:
                print(f"  {k + 1}/{len(jobs)} instances, {time.time() - t0:.0f} s")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} runs in {time.time() - t0:.0f} s -> {out}")
    if args.no_report:
        return
    from abrbench.matrix_report import build_matrix_report
    summary, chart = build_matrix_report(out)
    print(f"Summary: {summary}\nChart:   {chart}")


if __name__ == "__main__":
    main()
