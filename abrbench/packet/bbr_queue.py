"""Why BBR loses with a deep shared queue: link share during contention.

    .venv/bin/python -m abrbench.packet.bbr_queue

Reads the Cubic/BBR testbed sessions (results/packet_bbr.jsonl and
results/packet_bbr_extra.jsonl) on the two networks with a competing bulk
Cubic flow: `competing_flow` (bottleneck queue of one RTT) and `bufferbloat`
(400 ms queue). Every segment download is classed as inside or outside the
bulk flow's on-windows; for each class it reports the video flow's share of
the link (segment throughput / link rate) and the server's TCP state at the
end of the download (smoothed RTT, min RTT, cwnd; Linux TCP_INFO).

Writes results/bbr_deep_queue.md.
"""

from __future__ import annotations

import json
import statistics as st
from collections import defaultdict
from pathlib import Path

from abrbench.packet.emulate import network_for

ROOT = Path(__file__).resolve().parents[2]
FILES = [ROOT / "results" / "packet_bbr.jsonl", ROOT / "results" / "packet_bbr_extra.jsonl"]
NETS = ("competing_flow", "bufferbloat")
MSS = 1448


def collect(files=FILES) -> dict:
    agg = defaultdict(lambda: defaultdict(list))
    sessions = defaultdict(set)
    for f in files:
        if not f.exists():
            continue
        for line in f.read_text().splitlines():
            r = json.loads(line)
            if "error" in r or r["network"] not in NETS:
                continue
            sessions[(r["network"], r["server_cc"])].add((r["algorithm"], r["seed"]))
            _net, trace, windows, _q = network_for(r)
            tcp = r.get("tcp") or []
            for i, (_q2, t, ttfb, tr, size, _b, _s) in enumerate(r["segments"]):
                a, e = t + ttfb, t + ttfb + tr
                key = (r["network"], r["server_cc"], any(a < w1 and e > w0 for w0, w1 in windows))
                link = trace.piece_at(a)[0]
                if tr > 0.05 and link > 0:
                    agg[key]["share"].append(size * 8 / tr / link)
                end = tcp[i][1] if i < len(tcp) and tcp[i] else None
                if end:
                    agg[key]["rtt"].append(end["rtt_us"] / 1000)
                    agg[key]["min_rtt"].append(end["min_rtt_us"] / 1000)
                    agg[key]["cwnd"].append(end["cwnd"])
                    agg[key]["cap"].append(end["cwnd"] * MSS * 8 / max(end["rtt_us"] / 1e6, 1e-3) / max(link, 1))
            for k in ("qoe", "avg_bitrate_kbps"):
                agg[(r["network"], r["server_cc"], "session")][k].append(r[k])
    return {"agg": agg, "sessions": sessions}


def report(files=FILES) -> str:
    d = collect(files)
    agg, sessions = d["agg"], d["sessions"]
    med = lambda xs: st.median(xs) if xs else float("nan")  # noqa: E731
    L = ["# BBR with a shared bottleneck queue", "",
         "Video downloads from the Cubic/BBR testbed sessions on the two networks where a bulk Cubic flow "
         "shares the bottleneck during on-windows. Share = segment throughput / link rate; TCP state = "
         "the video server's TCP_INFO as the segment finishes. Cwnd-limited rate = cwnd x MSS / RTT, as a "
         "share of the link.", "",
         "| Network (queue) | Server | Bulk flow | Downloads | Share of link | Smoothed RTT | Min RTT | cwnd (packets) | cwnd-limited share |",
         "|---|---|---|---|---|---|---|---|---|"]
    for net, qd in (("competing_flow", "1 RTT"), ("bufferbloat", "400 ms")):
        for cc in ("cubic", "bbr"):
            for inwin in (True, False):
                g = agg.get((net, cc, inwin), {})
                if not g.get("share"):
                    continue
                L.append(f"| {net} ({qd}) | {cc} | {'on' if inwin else 'off'} | {len(g['share'])} | "
                         f"{med(g['share']):.2f} | {med(g['rtt']):.0f} ms | {med(g['min_rtt']):.0f} ms | "
                         f"{med(g['cwnd']):.0f} | {med(g['cap']):.2f} |")
    L += ["", "| Network | Server | Sessions | Mean QoE | Mean bitrate (kbps) |", "|---|---|---|---|---|"]
    for net in NETS:
        for cc in ("cubic", "bbr"):
            g = agg.get((net, cc, "session"), {})
            if g.get("qoe"):
                L.append(f"| {net} | {cc} | {len(sessions[(net, cc)])} | {st.mean(g['qoe']):+.2f} | "
                         f"{st.mean(g['avg_bitrate_kbps']):.0f} |")
    out = "\n".join(L) + "\n"
    (ROOT / "results" / "bbr_deep_queue.md").write_text(out)
    return out


if __name__ == "__main__":
    print(report())
