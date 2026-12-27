"""Choose Fugu-lite's prediction floor on validation instances, not the test matrix.

    .venv/bin/python -m abrbench.learned.floor_validation

Version 2/3 floor each predicted download time at MIN_FRACTION x (size / the
harmonic throughput estimate); 0.5 was fixed in advance. This study picks the
fraction on *validation* instances: every test-matrix case (all 24 networks,
CDN and protocol parts, three modes) played with validation seeds 500 and 501
(4G logs from the validation logs), so the test seeds 0-2 are not used.

Rule, fixed before running: candidates 0.5, 0.6, ..., 1.0 (and no floor as a
reference). The chosen fraction maximises the validation mean QoE averaged
over the three modes; candidates within 0.01 of the best count as tied and
the smallest tied fraction wins (the least intervention).

Caveat: the validation instances include network types Fugu-lite never
trained on (loss, satellite, ...), so the floor is no longer blind to them,
although its test instances are.

Writes results/fugu_floor_validation.md and .csv.
"""

from __future__ import annotations

import csv
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from abrbench.algorithms import RobustMPC, GuardedAlgorithm, BBA
from abrbench.learned.fugu import FuguLite
from abrbench.scenarios import BEHAVIOURS, NETWORKS, cdn_for, matrix_cases, protocol_for
from abrbench.sim.metrics import compute_metrics
from abrbench.sim.player import default_config, run_session
from abrbench.splits import IN_DISTRIBUTION, seed_for

ROOT = Path(__file__).resolve().parents[2]
FRACTIONS = [None, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
VAL_K = (0, 1)


def _name(f):
    return "none" if f is None else f"{f:.1f}"


def run(args):
    case, seed = args
    content, events, overrides = BEHAVIOURS[(case.mode, case.behaviour)].build(seed)
    network = NETWORKS[case.network].build(seed)
    config = default_config(case.mode, content.videos[0].segment_duration_s, **overrides)
    rows = []
    algos = [(_name(f), GuardedAlgorithm(FuguLite(min_fraction=f), BBA(), budget_s=1.0)) for f in FRACTIONS]
    algos.append(("robust_mpc", GuardedAlgorithm(RobustMPC(), BBA(), budget_s=1.0)))
    for name, algo in algos:
        log = run_session(algo, content, network, cdn=cdn_for(case.cdn), protocol=protocol_for(case.protocol),
                          config=config, events=events, seed=seed)
        m = compute_metrics(log)
        rows.append({"floor": name, "part": case.part, "mode": case.mode.value, "behaviour": case.behaviour,
                     "network": case.network, "category": NETWORKS[case.network].category,
                     "cdn": case.cdn, "protocol": case.protocol, "seed": seed,
                     "qoe": m.qoe, "rebuffer_time_s": m.rebuffer_time_s, "avg_bitrate_kbps": m.avg_bitrate_kbps})
    return rows


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    jobs = [(c, seed_for(c.network, "val", k)) for c in matrix_cases() for k in VAL_K]
    t0 = time.time()
    rows = []
    with ProcessPoolExecutor(args.workers) as pool:
        for part in pool.map(run, jobs, chunksize=4):
            rows += part
    print(f"{len(jobs)} validation instances in {time.time() - t0:.0f} s")
    out = ROOT / "results" / "fugu_floor_validation.csv"
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    names = [_name(f) for f in FRACTIONS] + ["robust_mpc"]
    modes = ["vod", "live", "ll_live"]
    by = defaultdict(list)
    for r in rows:
        by[(r["floor"], r["mode"])].append(r)
    score = {n: mean(mean(r["qoe"] for r in by[(n, m)]) for m in modes) for n in names}
    cands = [_name(f) for f in FRACTIONS if f is not None]
    best = max(score[c] for c in cands)
    chosen = min((c for c in cands if score[c] >= best - 0.01), key=float)

    def cell(n, m, pred, key="qoe"):
        return mean(r[key] for r in by[(n, m)] if pred(r))

    seen = lambda r: r["category"] in IN_DISTRIBUTION  # noqa: E731
    unseen = lambda r: r["category"] not in IN_DISTRIBUTION  # noqa: E731
    geo = lambda r: r["network"] == "geo_satellite"  # noqa: E731
    lines = ["# Fugu-lite prediction floor on validation instances", "",
             f"{len(jobs)} validation instances (every test-matrix case with validation seeds; "
             "test seeds 0-2 unused). Score = mean QoE averaged over the three modes. "
             "Rule fixed in advance: highest score; within 0.01 of the best, the smallest fraction.", "",
             "| Floor | Score | VOD | Live | Low-latency | VOD seen | VOD unseen | LL seen | LL unseen | GEO VOD stall (s) |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for n in names:
        mark = " **chosen**" if n == chosen else ""
        lines.append(f"| {n}{mark} | {score[n]:+.3f} | " + " | ".join(
            f"{cell(n, m, lambda r: True):+.3f}" for m in modes) +
            f" | {cell(n, 'vod', seen):+.3f} | {cell(n, 'vod', unseen):+.3f} | {cell(n, 'll_live', seen):+.3f}"
            f" | {cell(n, 'll_live', unseen):+.3f} | {cell(n, 'vod', geo, 'rebuffer_time_s'):.1f} |")
    lines += ["", f"Chosen fraction: {chosen}."]
    (ROOT / "results" / "fugu_floor_validation.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
