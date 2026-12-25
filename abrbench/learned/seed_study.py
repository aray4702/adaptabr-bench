"""How much do the learned algorithms' results depend on the training seed?

    .venv/bin/python -m abrbench.learned.seed_study [--seeds 0 1 2 3 4]

For each training seed k, runs models/seeds/fugu_lite_s<k>.npz and
models/seeds/pensieve_s<k>.npz on every test-matrix instance, then ranks
them per instance against the hand-designed algorithms (their runs are
read from results/matrix.csv, so run abrbench.matrix first). Reports the
spread across seeds and whether each phase 3 finding holds for every seed.

Writes results/seed_study.csv (learned runs) and results/seed_study.md.
"""

from __future__ import annotations

import argparse
import csv
import statistics as st
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from abrbench.algorithms import BBA, GuardedAlgorithm
from abrbench.learned.fugu import FuguLite
from abrbench.learned.nn import MODELS_DIR
from abrbench.learned.pensieve import Pensieve
from abrbench.matrix_report import _rank_groups, inst_key, is_learned, load
from abrbench.scenarios import BEHAVIOURS, NETWORKS, cdn_for, matrix_cases, protocol_for
from abrbench.sim.metrics import compute_metrics
from abrbench.sim.player import default_config, run_session
from abrbench.splits import IN_DISTRIBUTION

MODES = ["vod", "live", "ll_live"]
MODE_LABEL = {"vod": "VOD", "live": "Live", "ll_live": "Low-latency live"}
CDN_PROTO = [("vod", "cdn", "slow_origin"), ("vod", "protocol", "http/1.1-no-keepalive"),
             ("ll_live", "cdn", "no_chunked_cdn"), ("ll_live", "cdn", "slow_origin")]


def run(args):
    case, seed, train_seeds = args
    content, events, overrides = BEHAVIOURS[(case.mode, case.behaviour)].build(seed)
    network = NETWORKS[case.network].build(seed)
    config = default_config(case.mode, content.videos[0].segment_duration_s, **overrides)
    out = []
    for k in train_seeds:
        for name, algo in (("fugu_lite", FuguLite(MODELS_DIR / "seeds" / f"fugu_lite_s{k}.npz")),
                           ("pensieve", Pensieve(MODELS_DIR / "seeds" / f"pensieve_s{k}.npz"))):
            g = GuardedAlgorithm(algo, BBA(), budget_s=1.0)
            log = run_session(g, content, network, cdn=cdn_for(case.cdn), protocol=protocol_for(case.protocol),
                              config=config, events=events, seed=seed)
            out.append({"part": case.part, "mode": case.mode.value, "behaviour": case.behaviour,
                        "network": case.network, "network_category": NETWORKS[case.network].category,
                        "cdn": case.cdn, "protocol": case.protocol, "seed": seed, "algorithm": name,
                        "train_seed": k, "qoe": compute_metrics(log).qoe, "fallbacks": g.stats.fallbacks})
    return out


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def per_seed_stats(hand, learned, k):
    """Ranks and condition effects when seed k's two models join the hand-designed ones."""
    rows = [dict(r) for r in hand] + [dict(r, algorithm=r["algorithm"]) for r in learned if r["train_seed"] == k]
    groups = defaultdict(list)
    for r in rows:
        groups[inst_key(r)].append(r)
    _rank_groups(groups, "rank")
    core = [r for r in rows if r["part"] == "core"]
    out = {}
    for a in ("fugu_lite", "pensieve", "robust_mpc"):
        for m in MODES:
            for seen in (True, False):
                out[(a, m, seen)] = mean(r["rank"] for r in core if r["algorithm"].split("@")[0] == a
                                         and r["mode"] == m and (r["network_category"] in IN_DISTRIBUTION) == seen)
            out[(a, m, "qoe")] = mean(r["qoe"] for r in core if r["algorithm"].split("@")[0] == a and r["mode"] == m)
    base = {(r["mode"], r["behaviour"], r["network"], r["seed"], r["algorithm"]): r["qoe"] for r in core}
    for m, part, cond in CDN_PROTO:
        for a in ("fugu_lite", "pensieve", "robust_mpc"):
            key = "cdn" if part == "cdn" else "protocol"
            d = [r["qoe"] - base[(r["mode"], r["behaviour"], r["network"], r["seed"], r["algorithm"])]
                 for r in rows if r["part"] == part and r["mode"] == m and r[key] == cond
                 and r["algorithm"].split("@")[0] == a]
            out[(a, m, cond)] = mean(d)
    return out



def _read_rows(path: str) -> list[dict]:
    """Rows written by an earlier run, with their numbers restored."""
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ('seed', 'fallbacks', 'train_seed'):
            r[k] = int(float(r[k]))
        r["qoe"] = float(r["qoe"])
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--matrix", default="results/matrix.csv")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--reuse", action="store_true",
                    help="re-rank the learned runs already in results/seed_study.csv against the current matrix, without rerunning them")
    args = ap.parse_args()

    t0 = time.time()
    tasks = [(c, s, args.seeds) for c in matrix_cases() for s in range(3)]
    if args.reuse:
        learned = [r for r in _read_rows("results/seed_study.csv") if r["train_seed"] in args.seeds]
    else:
        with ProcessPoolExecutor(args.workers) as ex:
            learned = [r for part in ex.map(run, tasks, chunksize=8) for r in part]
        with open("results/seed_study.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(learned[0]))
            w.writeheader()
            w.writerows(learned)
    print(f"{len(learned)} learned runs in {time.time() - t0:.0f} s")

    hand = [r for r in load(args.matrix) if not is_learned(r["algorithm"])]
    for r in hand:
        r["seed"] = int(r["seed"])
    stats = {k: per_seed_stats(hand, learned, k) for k in args.seeds}
    seeds = args.seeds
    n_hand = len({r["algorithm"] for r in hand})

    def spread(key, f=".1f"):
        vals = [stats[k][key] for k in seeds]
        sd = f.replace("+", "")
        return (f"{st.mean(vals):{f}} ± {st.stdev(vals):{sd}} ({min(vals):{f}} to {max(vals):{f}})"
                if len(vals) > 1 else f"{vals[0]:{f}}")

    lines = ["# Learned algorithms across training seeds", "",
             f"{len(seeds)} training seeds per learned algorithm (seeds {', '.join(map(str, seeds))}), each run on "
             f"the full test matrix and ranked per instance against the {n_hand} hand-designed algorithms "
             f"({n_hand + 2} algorithms per ranking, as in the main matrix). Values are mean ± standard deviation across "
             f"seeds, with the range in brackets. RobustMPC's rank moves only because its two learned "
             f"competitors change.", "",
             "## Mean rank on seen and unseen network types", "",
             "| Algorithm | Mode | Seen | Unseen |", "|---|---|---|---|"]
    for a in ("fugu_lite", "pensieve", "robust_mpc"):
        for m in MODES:
            lines.append(f"| {a} | {MODE_LABEL[m]} | {spread((a, m, True))} | {spread((a, m, False))} |")
    lines += ["", "## Mean QoE (core part)", "", "| Algorithm | Mode | Mean QoE |", "|---|---|---|"]
    for a in ("fugu_lite", "pensieve"):
        for m in MODES:
            lines.append(f"| {a} | {MODE_LABEL[m]} | {spread((a, m, 'qoe'), '.3f')} |")
    lines += ["", "## QoE change under unseen CDN and protocol conditions", "",
              "| Mode | Condition | RobustMPC | Fugu-lite | Pensieve |", "|---|---|---|---|---|"]
    for m, _, cond in CDN_PROTO:
        lines.append(f"| {MODE_LABEL[m]} | {cond} | {spread(('robust_mpc', m, cond), '+.2f')} | "
                     f"{spread(('fugu_lite', m, cond), '+.2f')} | {spread(('pensieve', m, cond), '+.2f')} |")

    checks = [
        ("Fugu-lite ranks above RobustMPC on seen network types, VOD",
         lambda s: s[("fugu_lite", "vod", True)] < s[("robust_mpc", "vod", True)]),
        ("Fugu-lite ranks above RobustMPC on seen network types, live",
         lambda s: s[("fugu_lite", "live", True)] < s[("robust_mpc", "live", True)]),
        ("RobustMPC ranks above Fugu-lite on unseen network types, VOD",
         lambda s: s[("robust_mpc", "vod", False)] < s[("fugu_lite", "vod", False)]),
        ("RobustMPC ranks above Fugu-lite on unseen network types, live",
         lambda s: s[("robust_mpc", "live", False)] < s[("fugu_lite", "live", False)]),
        ("RobustMPC ranks above Pensieve on unseen network types, VOD and live",
         lambda s: all(s[("robust_mpc", m, False)] < s[("pensieve", m, False)] for m in ("vod", "live"))),
        ("Both learned algorithms rank worse on unseen than on seen types, VOD and live",
         lambda s: all(s[(a, m, False)] > s[(a, m, True)] for a in ("fugu_lite", "pensieve") for m in ("vod", "live"))),
        ("Pensieve ranks above RobustMPC in low-latency live (seen and unseen)",
         lambda s: all(s[("pensieve", "ll_live", x)] < s[("robust_mpc", "ll_live", x)] for x in (True, False))),
        ("A slow origin costs Fugu-lite at least 3x what it costs RobustMPC, VOD",
         lambda s: s[("fugu_lite", "vod", "slow_origin")] < 3 * s[("robust_mpc", "vod", "slow_origin")]),
    ]
    lines += ["", "## Do the phase 3 findings hold for every seed?", "",
              "| Finding | Seeds where it holds |", "|---|---|"]
    for text, f in checks:
        ok = [k for k in seeds if f(stats[k])]
        lines.append(f"| {text} | {len(ok)} of {len(seeds)}" + ("" if len(ok) == len(seeds) else
                     f" (fails for seed {', '.join(str(k) for k in seeds if k not in ok)})") + " |")
    fb = sum(r["fallbacks"] for r in learned)
    lines += ["", f"Guard fallbacks across the learned runs: {fb}.", ""]
    Path("results/seed_study.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
