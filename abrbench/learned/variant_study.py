"""Learned-algorithm variants on the full test matrix.

    .venv/bin/python -m abrbench.learned.variant_study [--variants NAME ...]

Runs each variant (registry below) on every test-matrix instance and ranks it
per instance against the hand-designed algorithms (read from
results/matrix.csv): one more than them per ranking, so ranks are comparable across
variants but not with the 11-algorithm tables of the main matrix. The
published models are included as reference rows. Reports mean rank on seen
and unseen network categories per mode, mean QoE, the worst network, and the
QoE change under unseen CDN and protocol conditions.

Writes results/variant_study.csv and results/variant_study.md.
"""

from __future__ import annotations

import argparse
import csv
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from abrbench.algorithms import BBA, GuardedAlgorithm
from abrbench.learned.fugu import FuguLite
from abrbench.learned.nn import MODELS_DIR
from abrbench.learned.pensieve import Pensieve
from abrbench.learned.seed_study import CDN_PROTO, MODE_LABEL, MODES, mean
from abrbench.matrix_report import _rank_groups, inst_key, is_learned, load
from abrbench.scenarios import BEHAVIOURS, NETWORKS, cdn_for, matrix_cases, protocol_for
from abrbench.sim.metrics import compute_metrics
from abrbench.sim.player import default_config, run_session
from abrbench.splits import IN_DISTRIBUTION

V = MODELS_DIR / "variants"
VARIANTS = {
    "fugu_lite": ("published model, version 1 (no floor)", lambda: FuguLite(min_fraction=None)),
    "fugu_lite_tuned": ("width and learning rate from the grid",
                        lambda: FuguLite(V / "fugu_lite_tuned.npz", min_fraction=None)),
    "fugu_lite_perstep": ("lookahead step as an input",
                          lambda: FuguLite(V / "fugu_lite_perstep.npz", per_step=True, min_fraction=None)),
    "fugu_lite_puffer": ("predictor trained on real Puffer downloads only",
                         lambda: FuguLite(V / "fugu_lite_puffer.npz", min_fraction=None)),
    "fugu_lite_mixed": ("predictor trained on simulator + Puffer",
                        lambda: FuguLite(V / "fugu_lite_mixed.npz", min_fraction=None)),
    "fugu_lite_hedged": ("published model; RobustMPC decides while the predictor trails the harmonic estimate",
                         lambda: FuguLite(hedge=True, min_fraction=None)),
    "fugu_lite_floor": ("published model; prediction floor at half the harmonic estimate (fugu_lite@2)",
                        lambda: FuguLite(min_fraction=0.5, chunk_aware_floor=False)),
    "fugu_lite_floor_chunks": ("published model; the floor's throughput leaves out chunked idle gaps (fugu_lite@3)",
                               lambda: FuguLite(min_fraction=0.5)),
    "fugu_lite_floor_09": ("published model; chunk-aware floor at 0.9, chosen on validation (fugu_lite@4)",
                           lambda: FuguLite()),
    "pensieve": ("published model", lambda: Pensieve()),
    "pensieve_tuned": ("learning rate and entropy schedule from the grid", lambda: Pensieve(V / "pensieve_tuned.npz")),
    "pensieve_conv": ("Pensieve's 1-D convolutions", lambda: Pensieve(V / "pensieve_conv.npz")),
}


def run(args):
    case, seed, names = args
    content, events, overrides = BEHAVIOURS[(case.mode, case.behaviour)].build(seed)
    network = NETWORKS[case.network].build(seed)
    config = default_config(case.mode, content.videos[0].segment_duration_s, **overrides)
    out = []
    for name in names:
        algo = VARIANTS[name][1]()
        g = GuardedAlgorithm(algo, BBA(), budget_s=1.0)
        log = run_session(g, content, network, cdn=cdn_for(case.cdn), protocol=protocol_for(case.protocol),
                          config=config, events=events, seed=seed)
        out.append({"part": case.part, "mode": case.mode.value, "behaviour": case.behaviour,
                    "network": case.network, "network_category": NETWORKS[case.network].category,
                    "cdn": case.cdn, "protocol": case.protocol, "seed": seed, "variant": name,
                    "qoe": compute_metrics(log).qoe, "fallbacks": g.stats.fallbacks,
                    "hedged": getattr(algo, "hedged_decisions", 0), "decisions": len(log.segments)})
    return out


def stats_for(hand, rows):
    allr = [dict(r) for r in hand] + [dict(r, algorithm=r["variant"]) for r in rows]
    groups = defaultdict(list)
    for r in allr:
        groups[inst_key(r)].append(r)
    _rank_groups(groups, "rank")
    mine = [r for r in allr if r["algorithm"] == rows[0]["variant"]]
    core = [r for r in mine if r["part"] == "core"]
    out = {}
    for m in MODES:
        for seen in (True, False):
            out[(m, seen)] = mean(r["rank"] for r in core if r["mode"] == m
                                  and (r["network_category"] in IN_DISTRIBUTION) == seen)
        out[(m, "qoe")] = mean(r["qoe"] for r in core if r["mode"] == m)
    by_net = defaultdict(list)
    for r in core:
        if r["mode"] == "vod":
            by_net[r["network"]].append(r["qoe"])
    worst = min(by_net, key=lambda n: mean(by_net[n]))
    out["worst"] = (worst, mean(by_net[worst]))
    base = {(r["mode"], r["behaviour"], r["network"], r["seed"]): r["qoe"] for r in core}
    for m, part, cond in CDN_PROTO:
        key = "cdn" if part == "cdn" else "protocol"
        out[(m, cond)] = mean(r["qoe"] - base[(r["mode"], r["behaviour"], r["network"], r["seed"])]
                              for r in mine if r["part"] == part and r["mode"] == m and r[key] == cond)
    out["hedged"] = sum(r["hedged"] for r in rows) / max(1, sum(r["decisions"] for r in rows))
    out["fallbacks"] = sum(r["fallbacks"] for r in rows)
    return out



def _read_rows(path: str) -> list[dict]:
    """Rows written by an earlier run, with their numbers restored."""
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ('seed', 'fallbacks', 'hedged', 'decisions'):
            r[k] = int(float(r[k]))
        r["qoe"] = float(r["qoe"])
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variants", nargs="+", default=list(VARIANTS))
    ap.add_argument("--matrix", default="results/matrix.csv")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--reuse", action="store_true",
                    help="re-rank the learned runs already in results/variant_study.csv against the current matrix, without rerunning them")
    args = ap.parse_args()
    t0 = time.time()
    names = [n for n in args.variants if n in VARIANTS]
    tasks = [(c, s, names) for c in matrix_cases() for s in range(3)]
    if args.reuse:
        rows = [r for r in _read_rows("results/variant_study.csv") if r["variant"] in names]
    else:
        with ProcessPoolExecutor(args.workers) as ex:
            rows = [r for part in ex.map(run, tasks, chunksize=8) for r in part]
        with open("results/variant_study.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    hand = [r for r in load(args.matrix) if not is_learned(r["algorithm"])]
    for r in hand:
        r["seed"] = int(r["seed"])
    st = {n: stats_for(hand, [r for r in rows if r["variant"] == n]) for n in names}
    n_hand = len({r["algorithm"] for r in hand})

    L = ["# Learned-algorithm variants", "",
         f"Each variant runs on all {len(tasks)} test-matrix instances and is ranked per instance against the {n_hand} "
         f"hand-designed algorithms ({n_hand + 1} per ranking; 1 = best). Ranks are comparable across variants, not with the "
         f"{n_hand + 2}-algorithm tables. Generated by abrbench/learned/variant_study.py"
         + (" (variant runs reused, re-ranked against the current matrix)." if args.reuse
            else f" in {time.time() - t0:.0f} s."), "",
         "## Mean rank on seen and unseen network categories", "",
         "| Variant | What changes | " + " | ".join(f"{MODE_LABEL[m]} seen | {MODE_LABEL[m]} unseen" for m in MODES)
         + " |", "|---|---|" + "---|---|" * len(MODES)]
    for n in names:
        s = st[n]
        L.append(f"| {n} | {VARIANTS[n][0]} | " + " | ".join(f"{s[(m, True)]:.1f} | {s[(m, False)]:.1f}" for m in MODES)
                 + " |")
    L += ["", "## Mean QoE, worst VOD network and unseen CDN / protocol conditions", "",
          "| Variant | VOD QoE | Live QoE | LL QoE | Worst VOD network (QoE) | " +
          " | ".join(f"{MODE_LABEL[m]} {c}" for m, _, c in CDN_PROTO) + " |",
          "|---|---|---|---|---|" + "---|" * len(CDN_PROTO)]
    for n in names:
        s = st[n]
        L.append(f"| {n} | {s[('vod', 'qoe')]:.3f} | {s[('live', 'qoe')]:.3f} | {s[('ll_live', 'qoe')]:.3f} | "
                 f"{s['worst'][0]} ({s['worst'][1]:.2f}) | " +
                 " | ".join(f"{s[(m, c)]:+.2f}" for m, _, c in CDN_PROTO) + " |")
    hedged = [n for n in names if st[n]["hedged"] > 0]
    for n in hedged:
        L += ["", f"{n}: RobustMPC made {st[n]['hedged']:.0%} of the decisions."]
    L += ["", f"Guard fallbacks: {sum(st[n]['fallbacks'] for n in names)}.", ""]
    Path("results/variant_study.md").write_text("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
