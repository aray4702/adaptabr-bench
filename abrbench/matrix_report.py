"""Summary tables and charts for the test-matrix CSV (abrbench/matrix.py).

    .venv/bin/python -m abrbench.matrix_report results/matrix.csv

Rankings use the mean rank of each algorithm within each instance (same
case and seed), so scenarios with different QoE scales count equally. QoE is
never compared across playback modes. CDN and protocol effects are paired
differences against the same algorithm, network, behaviour and seed with the
default CDN (all hits) and protocol (HTTP/1.1).
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from abrbench.report import INK, INK_2, GRID, AXIS, SURFACE
from abrbench.stats import bootstrap_mean

MODES = ["vod", "live", "ll_live"]
MODE_LABEL = {"vod": "VOD", "live": "Live", "ll_live": "Low-latency live"}
NUMERIC_SKIP = {"sim_version", "part", "mode", "behaviour", "network", "network_category", "cdn", "protocol",
                "trace_id", "algorithm"}


def load(path) -> list[dict]:
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k, v in r.items():
            if k in NUMERIC_SKIP:
                continue
            r[k] = float(v) if v not in ("", "None") else None
    return rows


def ordered(values):
    return list(dict.fromkeys(values))


def inst_key(r):
    return (r["part"], r["mode"], r["behaviour"], r["network"], r["cdn"], r["protocol"], r["seed"])


LEARNED = ("fugu_lite", "pensieve")


def is_learned(algo: str) -> bool:
    return algo.split("@")[0] in LEARNED


def _rank_groups(groups, field) -> None:
    for g in groups.values():
        g.sort(key=lambda r: -r["qoe"])
        i = 0
        while i < len(g):
            j = i
            while j + 1 < len(g) and abs(g[j + 1]["qoe"] - g[i]["qoe"]) < 1e-12:
                j += 1
            for k in range(i, j + 1):
                g[k][field] = (i + j) / 2 + 1
            i = j + 1


def add_ranks(rows) -> None:
    """`rank`: among all algorithms. `rank_hand`: among hand-designed ones only
    (learned algorithms excluded), so phase 2 comparisons stay on their scale."""
    groups, hand = defaultdict(list), defaultdict(list)
    for r in rows:
        groups[inst_key(r)].append(r)
        if not is_learned(r["algorithm"]):
            hand[inst_key(r)].append(r)
        else:
            r["rank_hand"] = None
    _rank_groups(groups, "rank")
    _rank_groups(hand, "rank_hand")


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def fmt(x, f=".2f"):
    return "–" if x is None else format(x, f)


def table(header, rows_, bold_min_cols=None):
    out = ["| " + " | ".join(header) + " |", "|---" * len(header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows_]
    return out


def rank_table(rows, algos, col_key, cols, where, field="rank"):
    """Mean rank of each algorithm per column value; bold the best per column."""
    cells = {}
    for c in cols:
        for a in algos:
            cells[(a, c)] = mean(r[field] for r in rows if where(r) and r[col_key] == c and r["algorithm"] == a)
    best = {c: min((cells[(a, c)] for a in algos if cells[(a, c)] is not None), default=None) for c in cols}
    body = []
    for a in algos:
        vals = []
        for c in cols:
            v = cells[(a, c)]
            s = fmt(v, ".1f")
            vals.append(f"**{s}**" if v is not None and best[c] is not None and abs(v - best[c]) < 1e-9 else s)
        body.append([a] + vals)
    return body, cells


def paired_delta(rows, part, field="qoe"):
    """(mode, condition, algorithm) -> list of deltas vs the default core run."""
    base = {}
    for r in rows:
        if r["part"] == "core":
            base[(r["mode"], r["behaviour"], r["network"], r["seed"], r["algorithm"])] = r
    out = defaultdict(list)
    key = "cdn" if part == "cdn" else "protocol"
    for r in rows:
        if r["part"] != part:
            continue
        b = base.get((r["mode"], r["behaviour"], r["network"], r["seed"], r["algorithm"]))
        if b is None or r[field] is None or b[field] is None:
            continue
        out[(r["mode"], r[key], r["algorithm"])].append(r[field] - b[field])
    return out


def build_summary(rows) -> tuple[list[str], dict]:
    add_ranks(rows)
    algos = ordered(r["algorithm"] for r in rows)
    n_alg = len(algos)
    core = [r for r in rows if r["part"] == "core"]
    lines = ["# Test matrix results", ""]
    counts = defaultdict(int)
    for r in rows:
        counts[(r["part"], r["mode"])] += 1
    seeds = len(ordered(r["seed"] for r in rows))
    n_inst = len({inst_key(r) for r in rows})
    lines += [
        f"Chunk-level simulation, sim {rows[0]['sim_version']}. {len(rows)} runs: {n_inst} instances "
        f"({seeds} seeds per case) × {n_alg} algorithms.",
        "",
        "Rankings are the mean rank of each algorithm within each instance (1 = best of "
        f"{n_alg}, by QoE), so every scenario counts equally whatever its QoE scale. QoE is never compared "
        "across playback modes. Bold is the best in each column.",
        "",
        "Runs per part and mode:",
        "",
    ]
    lines += table(["Part"] + [MODE_LABEL[m] for m in MODES],
                   [[p] + [str(counts[(p, m)]) for m in MODES] for p in ("core", "cdn", "protocol")])
    lines.append("")

    # Overall
    lines += ["## Overall ranking (core part: every behaviour × network, default CDN and protocol)", ""]
    hand_algos = [a for a in algos if not is_learned(a)]
    if len(hand_algos) < n_alg:
        lines += [f"Among all {n_alg} algorithms:", ""]
    body, overall = rank_table(core, algos, "mode", MODES, lambda r: True)
    lines += table(["Algorithm"] + [f"{MODE_LABEL[m]} (mean rank)" for m in MODES], body)
    lines.append("")
    if len(hand_algos) < n_alg:
        lines += [f"Among the {len(hand_algos)} hand-designed algorithms only (learned ones left out, "
                  "as in phase 2):", ""]
        body, _ = rank_table(core, hand_algos, "mode", MODES, lambda r: True, field="rank_hand")
        lines += table(["Algorithm"] + [f"{MODE_LABEL[m]} (mean rank)" for m in MODES], body)
        lines.append("")
    qoe_body = []
    for a in algos:
        qoe_body.append([a] + [fmt(mean(r["qoe"] for r in core if r["mode"] == m and r["algorithm"] == a), ".3f")
                               for m in MODES])
    lines += ["Mean QoE per segment (not comparable across modes):", ""]
    lines += table(["Algorithm"] + [MODE_LABEL[m] for m in MODES], qoe_body)
    lines.append("")

    # By network category and behaviour
    cats = ordered(r["network_category"] for r in core)
    heat = {}
    for m in MODES:
        sel = lambda r, m=m: r["mode"] == m
        lines += [f"## {MODE_LABEL[m]}: mean rank by network category", ""]
        body, cells = rank_table(core, algos, "network_category", cats, sel)
        heat[m] = cells
        lines += table(["Algorithm"] + cats, body)
        lines.append("")
        behs = ordered(r["behaviour"] for r in core if r["mode"] == m)
        lines += [f"## {MODE_LABEL[m]}: mean rank by user behaviour", ""]
        body, _ = rank_table(core, algos, "behaviour", behs, sel)
        lines += table(["Algorithm"] + behs, body)
        lines.append("")

    # Behaviour metrics
    lines += ["## Behaviour metrics (core part, means over networks and seeds)", ""]
    specs = [
        ("vod", "occasional_seek", "seek_latency_s", "VOD seek latency (s), occasional seeks"),
        ("vod", "repeated_seek", "seek_latency_s", "VOD seek latency (s), repeated seeks"),
        ("vod", "short_video_swipe", "join_delay_s", "VOD startup per short video (s)"),
        ("vod", "long_pause", "rebuffer_time_s", "VOD stall time (s), long pause"),
        ("live", "continuous", "latency_mean_s", "Live latency, mean (s)"),
        ("live", "continuous", "latency_p95_s", "Live latency, p95 (s)"),
        ("live", "dvr_seek_back", "seek_latency_s", "Live DVR seek latency (s)"),
        ("live", "channel_switch", "join_delay_s", "Live channel-switch startup (s)"),
        ("ll_live", "continuous", "latency_error_s", "LL latency error |lat − 3 s| (s)"),
        ("ll_live", "continuous", "rate_change_mean", "LL mean |playback rate − 1|"),
        ("ll_live", "short_pause_catch_up", "live_edge_jumps", "LL jumps to live edge after a pause"),
        ("ll_live", "channel_switch", "join_delay_s", "LL channel-switch startup (s)"),
    ]
    body = []
    for m, b, f, label in specs:
        vals = [fmt(mean(r[f] for r in core if r["mode"] == m and r["behaviour"] == b and r["algorithm"] == a),
                    ".3f" if f == "rate_change_mean" else ".2f") for a in algos]
        body.append([label] + vals)
    lines += table(["Metric"] + algos, body)
    lines.append("")

    # CDN and protocol parts
    deltas = {}
    for part, key in (("cdn", "cdn"), ("protocol", "protocol")):
        d = paired_delta(rows, part)
        deltas[part] = d
        title = "CDN conditions" if part == "cdn" else "Protocol setups"
        base = "all hits" if part == "cdn" else "HTTP/1.1"
        lines += [f"## {title}: QoE change against {base} (paired)", ""]
        for m in MODES:
            conds = ordered(c for (mm, c, _) in d if mm == m)
            if not conds:
                continue
            lines += [f"### {MODE_LABEL[m]}", ""]
            body = []
            for c in conds:
                all_d = [x for a in algos if not is_learned(a) for x in d.get((m, c, a), [])]
                iv = bootstrap_mean(all_d)
                body.append([c, f"{iv.mean:+.3f} [{iv.lo:+.3f}, {iv.hi:+.3f}]"]
                            + [fmt(mean(d.get((m, c, a), [])), "+.3f") for a in algos])
            lines += table([key, "Hand-designed algorithms [95% CI]"] + algos, body)
            lines.append("")
        if part == "cdn":
            lines += ["CDN diagnostics (means over algorithms):", ""]
            body = []
            for c in ordered(r["cdn"] for r in rows):
                sel = [r for r in rows if r["cdn"] == c]
                body.append([c, fmt(mean(r["cdn_hit_ratio"] for r in sel), ".2f"),
                             fmt(mean(r["ttfb_hit_ms"] for r in sel), ".0f"),
                             fmt(mean(r["ttfb_miss_ms"] for r in sel), ".0f")])
            lines += table(["CDN", "Hit ratio", "TTFB hit (ms)", "TTFB miss (ms)"], body)
            lines.append("")
        else:
            lines += ["Protocol diagnostics (means over algorithms, protocol part plus its HTTP/1.1 baseline):", ""]
            prot_rows = [r for r in rows if r["part"] == "protocol"]
            pnets = set(r["network"] for r in prot_rows)
            base_rows = [r for r in core if r["network"] in pnets
                         and (r["mode"], r["behaviour"]) in {(x["mode"], x["behaviour"]) for x in prot_rows}]
            body = []
            for p in ordered([r["protocol"] for r in base_rows] + [r["protocol"] for r in prot_rows]):
                sel = [r for r in base_rows + prot_rows if r["protocol"] == p]
                body.append([p, fmt(mean(r["join_delay_s"] for r in sel), ".2f"),
                             fmt(mean(r["rebuffer_time_s"] for r in sel), ".2f"),
                             fmt(mean(r["connections"] for r in sel), ".1f"),
                             fmt(mean(r["handover_breaks"] for r in sel), ".2f")])
            lines += table(["Protocol", "Join delay (s)", "Stall time (s)", "Connections", "Broken by handover"],
                           body)
            lines.append("")

    # Seen vs unseen network categories (the learned algorithms' training split)
    from abrbench.splits import IN_DISTRIBUTION
    lines += ["## Seen vs unseen network categories (core part)", "",
              "The learned algorithms (`fugu_lite`, `pensieve`) were trained only on the "
              f"*seen* categories ({', '.join(IN_DISTRIBUTION)}), with other seeds and other 4G logs "
              "than this matrix uses. *Unseen* categories never appeared in training; neither did any "
              "CDN condition or protocol setup. Mean rank within each instance (1 = best).", ""]
    split_cols, body = [], []
    for m in MODES:
        split_cols += [f"{MODE_LABEL[m]} seen", f"{MODE_LABEL[m]} unseen"]
    split_cells = {}
    for a in algos:
        vals = []
        for m in MODES:
            for seen in (True, False):
                v = mean(r["rank"] for r in core if r["mode"] == m and r["algorithm"] == a
                         and (r["network_category"] in IN_DISTRIBUTION) == seen)
                split_cells[(a, m, seen)] = v
                vals.append(v)
        body.append((a, vals))
    best = [min((v[i] for _, v in body if v[i] is not None), default=None) for i in range(len(split_cols))]
    lines += table(["Algorithm"] + split_cols,
                   [[a] + [f"**{fmt(v, '.1f')}**" if v is not None and abs(v - best[i]) < 1e-9 else fmt(v, ".1f")
                           for i, v in enumerate(vals)] for a, vals in body])
    lines.append("")

    fb = sum(r["fallbacks"] or 0 for r in rows)
    lines += [f"Guard fallbacks across all runs: {int(fb)}.", ""]
    return lines, {"algos": algos, "cats": cats, "heat": heat, "deltas": deltas, "n_alg": n_alg}


def write_charts(out_dir: Path, ctx) -> list[Path]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.colors import LinearSegmentedColormap
    except ImportError:
        return []
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 9, "text.color": INK,
                         "axes.labelcolor": INK, "xtick.color": INK_2, "ytick.color": INK_2})
    algos, cats, n_alg = ctx["algos"], ctx["cats"], ctx["n_alg"]
    paths = []

    # Heatmap of mean rank: one hue, darker = better rank.
    cmap = LinearSegmentedColormap.from_list("blue", ["#f2f7fd", "#9cc3ef", "#257de0", "#0f3f75"])
    fig, axes = plt.subplots(1, 3, figsize=(15, max(4.6, 1.6 + 0.24 * len(algos))), facecolor=SURFACE)
    for ax, m in zip(axes, MODES):
        cells = ctx["heat"][m]
        data = [[cells.get((a, c)) for c in cats] for a in algos]
        vals = [[(n_alg + 1 - v) if v is not None else 0 for v in row] for row in data]
        ax.imshow(vals, cmap=cmap, vmin=1, vmax=n_alg, aspect="auto")
        for i, row in enumerate(data):
            for j, v in enumerate(row):
                if v is None:
                    continue
                dark = (n_alg + 1 - v) > n_alg * 0.6
                ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=8,
                        color=SURFACE if dark else INK)
        ax.set_xticks(range(len(cats)), cats, rotation=40, ha="right")
        ax.set_yticks(range(len(algos)), algos if m == MODES[0] else [""] * len(algos))
        ax.set_title(MODE_LABEL[m], loc="left", fontsize=11, fontweight="bold", color=INK)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.tick_params(length=0)
    fig.suptitle("Mean rank by network category (1 = best; darker is better)", x=0.01, ha="left",
                 fontsize=13, fontweight="bold", color=INK)
    fig.text(0.01, 0.01, "Core part of the matrix: every user behaviour × network, default CDN and protocol. "
             "Values in results/matrix_summary.md.", fontsize=8, color=INK_2)
    fig.tight_layout(rect=(0, 0.04, 1, 0.94))
    p = out_dir / "matrix_ranks.png"
    fig.savefig(p, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    paths.append(p)

    # CDN and protocol effects: mean QoE change over all algorithms.
    fig, axes = plt.subplots(2, 3, figsize=(15, 8), facecolor=SURFACE)
    for row, part in enumerate(("cdn", "protocol")):
        d = ctx["deltas"][part]
        for col, m in enumerate(MODES):
            ax = axes[row][col]
            conds = ordered(c for (mm, c, _) in d if mm == m)
            ivs = [bootstrap_mean([x for a in algos if not is_learned(a) for x in d.get((m, c, a), [])])
                   for c in conds]
            ys = range(len(conds))
            ax.barh(list(ys), [iv.mean for iv in ivs], color="#257de0", height=0.6, zorder=2)
            ax.errorbar([iv.mean for iv in ivs], list(ys),
                        xerr=[[iv.mean - iv.lo for iv in ivs], [iv.hi - iv.mean for iv in ivs]],
                        fmt="none", ecolor=INK, elinewidth=1, capsize=2, zorder=3)
            ax.axvline(0, color=AXIS, lw=1, zorder=1)
            ax.set_yticks(list(ys), conds)
            ax.invert_yaxis()
            ax.grid(axis="x", color=GRID, lw=0.8, zorder=0)
            for s in ("top", "right", "left"):
                ax.spines[s].set_visible(False)
            ax.spines["bottom"].set_color(AXIS)
            ax.tick_params(length=0)
            what = "CDN condition" if part == "cdn" else "Protocol"
            ax.set_title(f"{MODE_LABEL[m]}: {what}", loc="left", fontsize=11, fontweight="bold", color=INK)
            if row == 1:
                ax.set_xlabel("QoE change per segment vs default (higher is better)")
    fig.suptitle(f"Effect of CDN conditions and protocols on QoE (mean over the "
                 f"{sum(not is_learned(a) for a in algos)} hand-designed algorithms, 95% CI)",
                 x=0.01, ha="left", fontsize=13, fontweight="bold", color=INK)
    fig.text(0.01, 0.01, "Paired against the same algorithm, network, behaviour and seed with all CDN hits "
             "and HTTP/1.1. Per-algorithm values in results/matrix_summary.md.", fontsize=8, color=INK_2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    p = out_dir / "matrix_cdn_protocol.png"
    fig.savefig(p, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    paths.append(p)
    return paths


def build_matrix_report(csv_path, out_dir=None):
    csv_path = Path(csv_path)
    out_dir = Path(out_dir) if out_dir else csv_path.parent
    rows = load(csv_path)
    lines, ctx = build_summary(rows)
    summary = out_dir / f"{csv_path.stem}_summary.md"
    summary.write_text("\n".join(lines))
    charts = write_charts(out_dir, ctx)
    return summary, charts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv")
    parser.add_argument("--out-dir")
    args = parser.parse_args()
    summary, charts = build_matrix_report(args.csv, args.out_dir)
    print(f"Summary: {summary}\nCharts:  {', '.join(map(str, charts)) or 'skipped (no matplotlib)'}")


if __name__ == "__main__":
    main()
