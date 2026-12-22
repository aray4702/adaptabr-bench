"""Turn the per-run CSV into a summary (means with 95% CIs, paired QoE
comparisons) and a small-multiples bar chart.

    .venv/bin/python -m abrbench.report results/mvp.csv
"""

from __future__ import annotations

import argparse
import csv
import itertools
from pathlib import Path

from abrbench.stats import Interval, bootstrap_mean, paired_difference

METRICS = [
    # key, label, unit, format, higher_is_better
    ("qoe", "QoE per segment", "", ".3f", True),
    ("avg_bitrate_kbps", "Average bitrate", "kbps", ".0f", True),
    ("rebuffer_time_s", "Stall time", "s", ".2f", False),
    ("switch_count", "Automatic switches", "", ".1f", False),
]
TABLE_METRICS = METRICS + [
    ("rebuffer_count", "Stalls", "", ".2f", False),
    ("startup_delay_s", "Startup delay", "s", ".2f", False),
]

# QoE variants from the Pensieve paper (see abrbench/sim/metrics.py).
QOE_VARIANTS = [
    ("qoe", "lin", "bitrate in Mbps, stalls x4.3"),
    ("qoe_log", "log", "ln(bitrate / lowest), stalls x2.66"),
    ("qoe_hd", "hd", "HD levels weighted heavily, stalls x8"),
]

# Reference palette (dataviz skill), light mode, categorical slots in fixed order.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK_2, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"


def load(path: str | Path) -> list[dict]:
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for key, *_ in TABLE_METRICS:
            r[key] = float(r[key])
        r["seed"] = int(r["seed"])
        for key, *_ in QOE_VARIANTS[1:]:
            v = r.get(key, "")
            r[key] = float(v) if v not in ("", None) else None
    return rows


def kendall_tau(order_a: list[str], order_b: list[str]) -> float:
    """Kendall rank correlation between two orderings of the same items."""
    pos_b = {x: i for i, x in enumerate(order_b)}
    n = len(order_a)
    if n < 2:
        return 1.0
    score = 0
    for i, j in itertools.combinations(range(n), 2):
        score += 1 if pos_b[order_a[i]] < pos_b[order_a[j]] else -1
    return score / (n * (n - 1) / 2)


def qoe_sensitivity(rows, traces, algos):
    """For each scenario and QoE variant: means, ranking, best algorithm and the
    algorithms not significantly different from it (paired, same instances)."""
    out = {}
    for t in traces:
        for key, short, _ in QOE_VARIANTS:
            sel = [r for r in rows if r["trace"] == t]
            if not sel or any(r.get(key) is None for r in sel):
                continue
            vals = {a: {(r["trace_id"], r["seed"]): r[key] for r in sel if r["algorithm"] == a} for a in algos}
            means = {a: bootstrap_mean(list(vals[a].values())) for a in algos}
            ranking = sorted(algos, key=lambda a: -means[a].mean)
            best = ranking[0]
            near = set()
            for a in algos:
                if a == best:
                    continue
                keys = sorted(vals[best].keys() & vals[a].keys())
                if not paired_difference([vals[best][k] for k in keys], [vals[a][k] for k in keys]).excludes_zero:
                    near.add(a)
            out[(t, short)] = {"means": means, "ranking": ranking, "best": best, "near": near}
    return out


def sensitivity_lines(sens, traces, algos) -> list[str]:
    variants = [short for _, short, _ in QOE_VARIANTS]
    lines = [
        "## QoE weight sensitivity",
        "",
        "Rankings under the three QoE variants of the Pensieve paper. Scores are on different",
        "scales, so only ranks are compared. " + "; ".join(f"**{sh}**: {desc}" for _, sh, desc in QOE_VARIANTS) + ".",
        "",
        "| Scenario | " + " | ".join(f"Best ({v})" for v in variants) + " | Kendall τ log vs lin | Kendall τ hd vs lin |",
        "|---" * (len(variants) + 3) + "|",
    ]
    for t in traces:
        cells = []
        for v in variants:
            d = sens.get((t, v))
            if d is None:
                cells.append("n/a")
                continue
            ties = f" (≈ {', '.join(a for a in d['ranking'] if a in d['near'])})" if d["near"] else ""
            cells.append(d["best"] + ties)
        taus = []
        for v in variants[1:]:
            if (t, v) in sens and (t, "lin") in sens:
                taus.append(f"{kendall_tau(sens[(t, 'lin')]['ranking'], sens[(t, v)]['ranking']):+.2f}")
            else:
                taus.append("n/a")
        lines.append(f"| {t} | " + " | ".join(cells) + " | " + " | ".join(taus) + " |")
    lines += ["", "Rank of each algorithm (1 = best) under lin / log / hd:", ""]
    lines += ["| Algorithm | " + " | ".join(traces) + " |", "|---" * (len(traces) + 1) + "|"]
    for a in algos:
        row = []
        for t in traces:
            ranks = [str(sens[(t, v)]["ranking"].index(a) + 1) if (t, v) in sens else "–" for v in variants]
            row.append(" / ".join(ranks))
        lines.append(f"| {a} | " + " | ".join(row) + " |")
    lines.append("")
    return lines


def ordered(values):
    return list(dict.fromkeys(values))


def summarise(rows: list[dict]):
    traces = ordered(r["trace"] for r in rows)
    algos = ordered(r["algorithm"] for r in rows)
    cells: dict[tuple[str, str, str], Interval] = {}
    for t in traces:
        for a in algos:
            sel = [r for r in rows if r["trace"] == t and r["algorithm"] == a]
            for key, *_ in TABLE_METRICS:
                cells[(t, a, key)] = bootstrap_mean([r[key] for r in sel])
    pairs = {}
    for t in traces:
        by_algo = {
            a: {(r["trace_id"], r["seed"]): r["qoe"] for r in rows if r["trace"] == t and r["algorithm"] == a}
            for a in algos
        }
        for a, b in itertools.combinations(algos, 2):
            keys = sorted(by_algo[a].keys() & by_algo[b].keys())
            pairs[(t, a, b)] = paired_difference([by_algo[a][k] for k in keys], [by_algo[b][k] for k in keys])
    return traces, algos, cells, pairs


def fmt_interval(iv: Interval, fmt: str) -> str:
    if iv.n == 1:
        return format(iv.mean, fmt)
    return f"{iv.mean:{fmt}} [{iv.lo:{fmt}}, {iv.hi:{fmt}}]"


def write_summary(path: Path, rows, traces, algos, cells, pairs, sens=None) -> None:
    lines = [
        "# MVP results",
        "",
        f"VOD, chunk-level simulation, every request a CDN hit, HTTP/1.1. {len(rows)} runs.",
        "Values are means over n trace instances, with 95% percentile-bootstrap confidence intervals",
        "in brackets. Higher is better for QoE and bitrate; lower for the rest. belgium_4g uses the",
        "Ghent 4G/LTE logs with bandwidth scaled by 0.1 (see data/belgium_4g/README.md).",
        "",
    ]
    for t in traces:
        lines += [f"## {t} (n = {cells[(t, algos[0], 'qoe')].n})", ""]
        header = "| Algorithm | " + " | ".join(
            f"{label} ({unit})" if unit else label for _, label, unit, _, _ in TABLE_METRICS
        )
        lines += [header + " |", "|---" * (len(TABLE_METRICS) + 1) + "|"]
        for a in algos:
            vals = " | ".join(fmt_interval(cells[(t, a, k)], f) for k, _, _, f, _ in TABLE_METRICS)
            lines.append(f"| {a} | {vals} |")
        lines += ["", "Paired QoE difference (same trace instances and seeds):", ""]
        lines += ["| Comparison | Mean difference [95% CI] | CI excludes 0? |", "|---|---|---|"]
        for (pt, a, b), iv in pairs.items():
            if pt != t:
                continue
            verdict = ("yes, " + (a if iv.mean > 0 else b) + " higher") if iv.excludes_zero else "no"
            lines.append(f"| {a} − {b} | {fmt_interval(iv, '+.3f')} | {verdict} |")
        lines.append("")
    if sens:
        lines += sensitivity_lines(sens, traces, algos)
    path.write_text("\n".join(lines))


def write_chart(path: Path, traces, algos, cells, summary_name: str) -> bool:
    """Small multiples, one panel per metric; grouped bars with 95% CI whiskers.
    Returns False (and writes nothing) when Matplotlib is not installed."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 10,
        "axes.edgecolor": AXIS,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "axes.labelcolor": INK_2,
    })
    n_by_trace = {t: cells[(t, algos[0], "qoe")].n for t in traces}
    fig, axes = plt.subplots(2, 2, figsize=(12, 8.4), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    k = len(algos)
    group_w = 0.74
    slot = group_w / k
    for ax, (key, label, unit, fmt, higher) in zip(axes.flat, METRICS):
        ax.set_facecolor(SURFACE)
        for i, a in enumerate(algos):
            ivs = [cells[(t, a, key)] for t in traces]
            xs = [g - group_w / 2 + slot * (i + 0.5) for g in range(len(traces))]
            means = [iv.mean for iv in ivs]
            ax.bar(xs, means, width=slot - 0.02, color=SERIES[i], label=a, zorder=2)
            ax.errorbar(
                xs,
                means,
                yerr=[[iv.mean - iv.lo for iv in ivs], [iv.hi - iv.mean for iv in ivs]],
                fmt="none",
                ecolor=INK,
                elinewidth=1.2,
                capsize=3,
                capthick=1.2,
                zorder=3,
            )
        ax.set_xticks(range(len(traces)), [f"{t}\n(n = {n_by_trace[t]})" for t in traces])
        ax.tick_params(axis="x", length=0, pad=6)
        ax.tick_params(axis="y", length=0)
        ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.axhline(0, color=AXIS, linewidth=1, zorder=1)
        title = label + (f" ({unit})" if unit else "")
        ax.set_title(title, loc="left", fontsize=12, fontweight="bold", color=INK, pad=10)
        ax.text(1.0, 1.0, "higher is better" if higher else "lower is better", transform=ax.transAxes,
                ha="right", va="bottom", fontsize=9.5, color=INK_2)
    fig.text(0.012, 0.975, "ABR algorithms by bandwidth scenario (VOD, chunk-level simulation)",
             fontsize=15, fontweight="bold", color=INK, va="top")
    fig.text(0.012, 0.942, "Bars are means over n trace instances; whiskers are 95% bootstrap confidence "
             "intervals. belgium_4g: real 4G logs scaled ×0.1.", fontsize=10, color=INK_2, va="top")
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.006, 0.925), ncol=k, frameon=False,
               fontsize=10, handlelength=1.0, handleheight=1.0, columnspacing=1.6, labelcolor=INK)
    fig.text(0.012, 0.012, f"Exact values and paired comparisons: {summary_name}", fontsize=8.5, color=INK_2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.885), h_pad=3.0, w_pad=3.0)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)
    return True



def build_report(csv_path: str | Path, out_dir: str | Path | None = None) -> tuple[Path, Path | None]:
    csv_path = Path(csv_path)
    out_dir = Path(out_dir) if out_dir else csv_path.parent
    rows = load(csv_path)
    traces, algos, cells, pairs = summarise(rows)
    summary = out_dir / f"{csv_path.stem}_summary.md"
    chart = out_dir / f"{csv_path.stem}_chart.png"
    write_summary(summary, rows, traces, algos, cells, pairs, qoe_sensitivity(rows, traces, algos))
    drawn = write_chart(chart, traces, algos, cells, summary.name)
    return summary, chart if drawn else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv")
    parser.add_argument("--out-dir")
    args = parser.parse_args()
    summary, chart = build_report(args.csv, args.out_dir)
    print(f"Summary: {summary}\nChart:   {chart or 'skipped (install matplotlib: pip install -r requirements.txt)'}")


if __name__ == "__main__":
    main()
