"""MVP run: VOD, chunk-level, every request a CDN hit, HTTP/1.1.
Runs Throughput / BBA (Pensieve variant) / RobustMPC / BBA-0 / BOLA / dash.js dynamic on synthetic dynamic-bandwidth traces and the
Belgium 4G logs, prints a table and writes one CSV row per (trace, algorithm,
seed), plus a summary with confidence intervals and a chart.

    .venv/bin/python -m abrbench.run_mvp [--seeds 30] [--out results/mvp.csv]
"""

from __future__ import annotations

import argparse
import csv
import statistics
from pathlib import Path

from abrbench import SIM_VERSION, traces
from abrbench.report import build_report
from abrbench.algorithms import BBA, BBA0, BOLA, DashDynamic, GuardedAlgorithm, RobustMPC, ThroughputRule
from abrbench.sim.metrics import compute_metrics
from abrbench.sim.network import NetworkModel
from abrbench.sim.player import run_vod_session
from abrbench.sim.video import synthetic_vod


def scenario_instances(seeds: int, real_trace_dir: str | None):
    """(scenario, trace instance, seed) triples. Synthetic scenarios draw one
    instance per seed; the real 4G scenario runs every trace once."""
    out = []
    for seed in range(seeds):
        out.append(("step_drop", traces.step_drop(seed=seed), seed))
        out.append(("oscillation", traces.oscillation(seed=seed), seed))
        out.append(("markov", traces.markov(seed=seed), seed))
    if real_trace_dir and Path(real_trace_dir).is_dir():
        for k, trace in enumerate(traces.ghent_4g_traces(real_trace_dir)):
            out.append(("belgium_4g", trace, k))
    return out


def algorithms():
    return [
        GuardedAlgorithm(ThroughputRule(), BBA()),
        GuardedAlgorithm(BBA(), BBA()),
        GuardedAlgorithm(RobustMPC(), BBA(), budget_s=1.0),
        GuardedAlgorithm(BBA0(), BBA()),
        GuardedAlgorithm(BOLA(), BBA()),
        GuardedAlgorithm(DashDynamic(), BBA()),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", type=int, default=30, help="trace instances (and video seeds) per scenario")
    parser.add_argument("--out", default="results/mvp.csv")
    parser.add_argument("--real-traces", default="data/belgium_4g/raw",
                        help="folder of Ghent 4G logs (scaled x0.1); skipped if missing")
    args = parser.parse_args()

    rows = []
    for scenario, trace, seed in scenario_instances(args.seeds, args.real_traces):
        video = synthetic_vod(seed=seed)
        network = NetworkModel(trace)
        for algo in algorithms():
            log = run_vod_session(algo, video, network, seed=seed)
            m = compute_metrics(log)
            lat = sorted(algo.stats.latencies_s)
            rows.append(
                {
                    "sim_version": SIM_VERSION,
                    "trace": scenario,
                    "trace_id": trace.name,
                    "video": video.name,
                    "seed": seed,
                    "algorithm": algo.label,
                    **m.as_dict(),
                    "fallbacks": algo.stats.fallbacks,
                    "decision_p50_ms": lat[len(lat) // 2] * 1000,
                    "decision_max_ms": lat[-1] * 1000,
                }
            )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    cols = [
        ("startup_delay_s", "startup s", ".2f"),
        ("avg_bitrate_kbps", "bitrate kbps", ".0f"),
        ("rebuffer_count", "stalls", ".1f"),
        ("rebuffer_time_s", "stall s", ".2f"),
        ("switch_count", "switches", ".1f"),
        ("qoe", "QoE", ".3f"),
        ("decision_p50_ms", "p50 ms", ".2f"),
        ("fallbacks", "fallbacks", ".0f"),
    ]
    header = f"{'trace':<12} {'algorithm':<18}" + "".join(f"{label:>13}" for _, label, _ in cols)
    print(header)
    print("-" * len(header))
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        groups.setdefault((r["trace"], r["algorithm"]), []).append(r)
    for (trace_name, algo_name), rs in groups.items():
        cells = "".join(f"{statistics.mean(r[k] for r in rs):>13{fmt}}" for k, _, fmt in cols)
        print(f"{trace_name:<12} {algo_name:<18}{cells}")
    summary, chart = build_report(out)
    print(f"\n{len(rows)} runs; means per scenario.")
    print(f"CSV: {out}\nSummary with 95% CIs: {summary}\nChart: {chart}")


if __name__ == "__main__":
    main()
