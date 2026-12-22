"""Per-trace diagnosis: why did an algorithm win or lose on one trace?

Replays one VOD session per algorithm on a single trace and draws, for each
algorithm, the chosen bitrate against the link bandwidth (left) and the buffer
level with stalls marked (right). It also writes a short text report: total
stall per algorithm and, for the worst stall, what the buffer and the chosen
quality were going into it.

    .venv/bin/python -m abrbench.diagnose --ghent train_0003
    .venv/bin/python -m abrbench.diagnose --scenario markov --seed 0

`--ghent NAME` replays one Ghent 4G log exactly as abrbench.run_mvp does (same
x0.1 scaling and video seed), so the numbers match results/mvp.csv.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from abrbench.report import AXIS, GRID, INK, INK_2, SERIES, SURFACE
from abrbench.run_mvp import algorithms
from abrbench.scenarios import NETWORKS
from abrbench.sim.metrics import compute_metrics
from abrbench.sim.network import NetworkModel
from abrbench.sim.player import SessionLog, run_vod_session
from abrbench.sim.video import synthetic_vod
from abrbench import traces

STALL = "#d03b3b"  # critical status colour, always labelled "stall"


def load(args) -> tuple[str, NetworkModel, int]:
    if args.ghent:
        all_traces = traces.ghent_4g_traces(args.real_traces)
        for k, t in enumerate(all_traces):
            if t.name.endswith(args.ghent):
                return t.name, NetworkModel(t), k  # video seed = position, as in run_mvp
        raise SystemExit(f"no Ghent log matching {args.ghent!r} in {args.real_traces}")
    net = NETWORKS[args.scenario].build(args.seed)
    return f"{args.scenario}_seed{args.seed}", net, args.seed


def buffer_points(log: SessionLog) -> tuple[list[float], list[float]]:
    """Buffer level at each request and download end, plus zero for every stall."""
    pts = []
    for s in log.segments:
        pts += [(s.request_time_s, s.buffer_before_s), (s.request_time_s + s.ttfb_s + s.transfer_time_s, s.buffer_after_s)]
    for st, d in log.stalls:
        pts = [(x, y) for x, y in pts if not st < x < st + d]
        pts += [(st, 0.0), (st + d, 0.0)]
    pts.sort()  # (time, level): a stall's closing 0 comes before the refilled level
    return [x for x, _ in pts], [y for _, y in pts]


def outages(net: NetworkModel, below_bps: float = 100e3, min_s: float = 5.0, step: float = 0.5):
    """Periods of at least `min_s` with the link below `below_bps`."""
    out, start, t = [], None, 0.0
    while t <= net.trace.duration_s:
        if net.bandwidth_at(t) < below_bps:
            start = t if start is None else start
        elif start is not None:
            if t - start >= min_s:
                out.append((start, t))
            start = None
        t += step
    if start is not None and t - start >= min_s:
        out.append((start, t))
    return out


def explain(name: str, log: SessionLog, net: NetworkModel) -> list[str]:
    m = compute_metrics(log)
    out = [f"- **{name}**: {m.rebuffer_time_s:.1f} s stalled in {m.rebuffer_count} stalls, "
           f"avg bitrate {m.avg_bitrate_kbps:.0f} kbps, {m.switch_count} switches."]
    last = log.segments[-1]
    out.append(f"  Buffer peaked at {max(s.buffer_after_s for s in log.segments):.1f} s; last download "
               f"finished at t={last.request_time_s + last.ttfb_s + last.transfer_time_s:.0f} s.")
    if not log.stalls:
        return out
    start, dur = max(log.stalls, key=lambda s: s[1])
    seg = next((s for s in log.segments
                if s.request_time_s <= start <= s.request_time_s + s.ttfb_s + s.transfer_time_s), None)
    if seg is None:
        return out
    end = seg.request_time_s + seg.ttfb_s + seg.transfer_time_s
    mean_bw = net.bytes_between(seg.request_time_s, end) * 8 / max(end - seg.request_time_s, 1e-9)
    out.append(
        f"  Worst stall {dur:.1f} s at t={start:.0f} s: segment {seg.index} was requested at "
        f"t={seg.request_time_s:.0f} s at {seg.bitrate_bps / 1000:.0f} kbps with {seg.buffer_before_s:.1f} s "
        f"of buffer; the link averaged {mean_bw / 1000:.0f} kbps while it downloaded "
        f"({seg.ttfb_s + seg.transfer_time_s:.1f} s).")
    return out


def draw(path: Path, title: str, net: NetworkModel, runs: list[tuple[str, int, SessionLog]]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 9.5, "axes.edgecolor": AXIS, "xtick.color": INK_2, "ytick.color": INK_2,
                         "axes.labelcolor": INK_2, "axes.spines.top": False, "axes.spines.right": False})
    n = len(runs)
    fig, axes = plt.subplots(n, 2, figsize=(13, 1.9 * n + 1.3), dpi=150, sharex=True, squeeze=False)
    fig.patch.set_facecolor(SURFACE)
    end = max(s.request_time_s + s.ttfb_s + s.transfer_time_s for _, _, log in runs for s in log.segments)
    step = 0.5
    ts = [k * step for k in range(int(end / step) + 1)]
    bw = [net.bandwidth_at(t) / 1000 for t in ts]
    ymax = max(max(bw), max(s.bitrate_bps / 1000 for _, _, log in runs for s in log.segments)) * 1.08
    bmax = max(y for _, _, log in runs for y in buffer_points(log)[1]) * 1.1 + 1

    for row, (name, colour_idx, log) in enumerate(runs):
        colour = SERIES[colour_idx % len(SERIES)]
        a, b = axes[row]
        for ax in (a, b):
            ax.set_facecolor(SURFACE)
            ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
            for st, d in log.stalls:
                ax.axvspan(st, st + d, color=STALL, alpha=0.14, linewidth=0, zorder=1)
        a.fill_between(ts, bw, step="post", color="#d9d9d9", linewidth=0, zorder=1, label="link bandwidth")
        xs = [s.request_time_s for s in log.segments]
        a.step(xs, [s.bitrate_bps / 1000 for s in log.segments], where="post", color=colour, linewidth=2,
               zorder=3, label="chosen bitrate")
        a.set_ylim(0, ymax)
        a.set_ylabel("kbps")
        bx, by = buffer_points(log)
        b.plot(bx, by, color=colour, linewidth=2, zorder=3)
        b.set_ylim(0, bmax)
        b.set_ylabel("buffer (s)")
        stalled = sum(d for _, d in log.stalls)
        a.set_title(name, loc="left", fontsize=10.5, fontweight="bold", color=INK, pad=4)
        b.set_title(f"stalled {stalled:.1f} s" if stalled else "no stalls", loc="left", fontsize=10,
                    color=STALL if stalled else INK_2, pad=4)
    axes[-1][0].set_xlabel("time (s)")
    axes[-1][1].set_xlabel("time (s)")
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    handles, labels = axes[0][0].get_legend_handles_labels()
    handles[1] = Line2D([], [], color=INK_2, linewidth=2)
    labels[1] = "chosen bitrate (one colour per algorithm)"
    handles.append(Patch(color=STALL, alpha=0.14))
    labels.append("stall")
    fig.legend(handles, labels, loc="upper right", ncol=3, frameon=False, fontsize=9.5, labelcolor=INK)
    fig.suptitle(title, x=0.012, ha="left", fontsize=13, fontweight="bold", color=INK)
    fig.text(0.012, 0.004, "Chosen bitrate starts at each request. Buffer is sampled at each request and download end, and "
             "is 0 during stalls; dips inside a download are not shown.", fontsize=8.5, color=INK_2)
    fig.tight_layout(rect=(0, 0.02, 1, 0.965))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--ghent", help="Ghent 4G log name, e.g. train_0003")
    src.add_argument("--scenario", choices=sorted(NETWORKS), help="network scenario from abrbench.scenarios")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--real-traces", default="data/belgium_4g/raw")
    p.add_argument("--outdir", default="results")
    args = p.parse_args()

    name, net, seed = load(args)
    video = synthetic_vod(seed=seed)
    runs, lines = [], [f"# Diagnosis: {name}", "", f"VOD, {video.name}, {len(video.segment_sizes)} segments. "
                       f"Link average {net.bytes_between(0, net.trace.duration_s) * 8 / net.trace.duration_s / 1e6:.2f} Mbps over {net.trace.duration_s:.0f} s."]
    gaps = outages(net)
    lines += ["Link below 100 kbps for 5 s or more: " + (", ".join(f"t={a:.0f}-{b:.0f} s" for a, b in gaps) or "never") + ".", ""]
    for k, algo in enumerate(algorithms()):
        log = run_vod_session(algo, video, net, seed=seed)
        runs.append((algo.label, k, log))
        lines += explain(algo.label, log, net)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"diagnose_{name.removeprefix('report_')}"
    (out / f"{stem}.md").write_text("\n".join(lines) + "\n")
    draw(out / f"{stem}.png", f"Per-trace diagnosis: {name.removeprefix('report_')}", net, runs)
    print("\n".join(lines))
    print(f"\nWrote {out / (stem + '.md')} and {out / (stem + '.png')}")


if __name__ == "__main__":
    main()
