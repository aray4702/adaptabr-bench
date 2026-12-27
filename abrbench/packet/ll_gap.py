"""Why the simulator is optimistic about the chunk-timing rules in low-latency live.

    .venv/bin/python -m abrbench.packet.ll_gap

Reads the low-latency sessions of results/packet_control.jsonl (real TCP, the
testbed serving each 0.5 s chunk when it exists) and writes results/ll_gap.md:

1. Per download: every real download is replayed through the simulator's
   transfer model from its real first byte, chunk by chunk, with each chunk
   released when it exists. The table shows how much later the real download
   finished, with chunks arriving 0, 0.5 (the one-way delay) or 1 RTT after
   they exist.
2. Per session: the simulator rerun on the same cases with the two analysis
   switches of abrbench/sim/player.py: the delay of each chunk's arrival
   (CHUNK_DELAY_RTT), and whether chunks are timed from when they exist, as the
   testbed client does, or from their first byte, as dash.js does
   (CHUNK_TIMING_FROM_PRODUCTION).
3. Where the extra delay comes from: each live-edge download compared with
   its physical minimum (chunk release, serialisation at the link rate, and
   the testbed's one-way delay, which is the whole RTT because netem delays
   only the data direction), split by what the server's TCP_INFO snapshots
   show: whether the congestion window restarted, and whether the last chunk
   was already on the wire when the server wrote its trailer.
"""

from __future__ import annotations

import json
import statistics as st
from collections import defaultdict
from pathlib import Path

from abrbench import SIM_VERSION
from abrbench.algorithms import ThroughputRule
from abrbench.packet.client import session_inputs
from abrbench.packet.compare import simulate
from abrbench.scenarios import NETWORKS, protocol_for
from abrbench.sim import player
from abrbench.sim.cdn import AllHitCdn
from abrbench.sim.transport import TransferCaps

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "results/packet_control.jsonl"
OUT = ROOT / "results/ll_gap.md"
DELAYS = (0.0, 0.5, 1.0)
VARIANTS = [  # (label, delay in RTTs, timed from production)
    ("As published: no delay, timed from first byte", 0.0, False),
    ("One-way delay (0.5 RTT), timed from first byte", 0.5, False),
    ("No delay, timed from production", 0.0, True),
    ("One-way delay, timed from production", 0.5, True),
    ("1 RTT, timed from first byte", 1.0, False),
    ("1 RTT, timed from production", 1.0, True),
]


def sessions() -> list[dict]:
    rows = [json.loads(line) for line in RAW.read_text().splitlines()]
    return [r for r in rows if r.get("mode") == "ll_live" and "error" not in r]


def replay(r: dict) -> list[tuple[str, int, dict[float, float]]]:
    """(network, quality, {delay: real end - predicted end}) per download."""
    content, cfg, events = session_inputs(r)
    net = NETWORKS[r["network"]].build(r["seed"])
    proto = protocol_for(r["protocol"])
    proto.reset()
    eng = player._Engine(ThroughputRule(), content, net, AllHitCdn(), proto, cfg, events, r["seed"])
    v, k = content.videos[0], content.chunks_per_segment
    index = {(q, s): i for i, row in enumerate(v.segment_sizes) for q, s in enumerate(row)}
    fit = proto.fit()
    out = []
    for q, t, ttfb, tr, size, _buf, flag in r["segments"]:
        i = index.get((q, size))
        if i is None or flag:
            continue
        first = t + ttfb
        rtt = net.base_rtt_at(t) + net.queue_delay_at(t) * proto.queue_seen()
        late = {}
        for d in DELAYS:
            cap = TransferCaps(fit, net, first, rtt, False, None)
            cur = first
            for j in range(k):
                cur = net.transfer_end(max(cur, eng.chunk_available(i, j, k) + d * rtt), size / k, cap)
            late[d] = first + tr - cur
        out.append((r["network"], q, late))
    return out


def run_variant(rows: list[dict], delay: float, production: bool) -> list[tuple[dict, dict]]:
    old = player.CHUNK_DELAY_RTT, player.CHUNK_TIMING_FROM_PRODUCTION
    player.CHUNK_DELAY_RTT, player.CHUNK_TIMING_FROM_PRODUCTION = delay, production
    try:
        return [(r, simulate(r)) for r in rows]
    finally:
        player.CHUNK_DELAY_RTT, player.CHUNK_TIMING_FROM_PRODUCTION = old


CLEAN = ("markov", "step_drop", "outage_short", "rtt_200ms", "geo_satellite")  # no loss, no competing flow
RESTART = (12, 16)  # window at the trailer <= 12 packets (Linux's initial 10, plus ACKs) from >= 16 at the request


def mechanisms(rows: list[dict]) -> tuple[list[tuple], dict]:
    """Window snapshots per (network, quality) and excess over the physical minimum per cell."""
    snaps, cells = defaultdict(list), defaultdict(list)
    for r in rows:
        if r["network"] not in CLEAN:
            continue
        content, cfg, events = session_inputs(r)
        net = NETWORKS[r["network"]].build(r["seed"])
        proto = protocol_for(r["protocol"])
        proto.reset()
        eng = player._Engine(ThroughputRule(), content, net, AllHitCdn(), proto, cfg, events, r["seed"])
        v, k = content.videos[0], content.chunks_per_segment
        index = {(q, s): i for i, row in enumerate(v.segment_sizes) for q, s in enumerate(row)}
        for (q, t, ttfb, tr, size, _b, flag), (snd, end) in zip(r["segments"], r["tcp"]):
            i = index.get((q, size))
            if i is None or flag or not snd or not end or t + ttfb >= eng.chunk_available(i, k - 1, k):
                continue  # live-edge downloads only: requested before the segment existed
            rtt = net.base_rtt_at(t)
            bounds = [size * (j + 1) // k for j in range(k)]
            link, prev = t, 0  # the request reaches the server at once (no uplink delay in the testbed)
            for j in range(k):
                link = net.transfer_end(max(link, eng.chunk_available(i, j, k)), bounds[j] - prev)
                prev = bounds[j]
            excess = (t + ttfb + tr - (link + rtt)) / rtt
            last_pkts = (size - bounds[k - 2]) / 1448
            restarted = end["cwnd"] <= RESTART[0] and snd["cwnd"] >= RESTART[1]
            out = end["in_flight"] >= last_pkts - 1
            snaps[(r["network"], q)].append((size / k / 1448, snd["cwnd"], end["cwnd"], end["in_flight"], restarted))
            cells[(rtt, restarted, out)].append(excess)
    return sorted(snaps.items()), cells


def _m(xs) -> float:
    xs = list(xs)
    return st.mean(xs) if xs else float("nan")


def report() -> str:
    rows = sessions()
    L = ["# The low-latency gap: real TCP against the simulator", "",
         f"Generated by `abrbench.packet.ll_gap` from {RAW.relative_to(ROOT)} ({len(rows)} low-latency "
         f"sessions, simulator {SIM_VERSION}).", "",
         "## 1. Per download", "",
         "Each real download replayed through the simulator's transfer model from its real first byte, "
         "each 0.5 s chunk released when it exists. Median of real end − predicted end, in seconds, with "
         "chunks arriving 0, 0.5 or 1 RTT after they exist.", "",
         "| Network | RTT | Downloads | No delay | 0.5 RTT | 1 RTT |", "|---|---|---|---|---|---|"]
    by = defaultdict(list)
    for r in rows:
        for net, _q, late in replay(r):
            by[net].append(late)
    for net, ls in by.items():
        rtt = NETWORKS[net].build(0).base_rtt_at(0.0)
        L.append(f"| {net} | {rtt * 1000:.0f} ms | {len(ls)} | "
                 + " | ".join(f"{st.median(x[d] for x in ls):+.3f}" for d in DELAYS) + " |")
    allv = [x for ls in by.values() for x in ls]
    L.append(f"| **all** | | {len(allv)} | " + " | ".join(f"{st.median(x[d] for x in allv):+.3f}" for d in DELAYS)
             + " |")

    L += ["", "## 2. Per session", "",
          "The simulator rerun on the same cases and seeds. *Timed from production*: each chunk's transfer "
          "time counts from when the chunk exists (or the previous chunk ended), as the testbed client "
          "measured it; *from first byte*: from when its first byte arrives, as dash.js measures. Errors are "
          "mean absolute differences per session.", "",
          "| Variant | QoE error | Bitrate error (kbps) | Stall error (s) | Switch error | Latency error (s) |",
          "|---|---|---|---|---|---|"]
    per_algo = {}
    for label, d, prod in VARIANTS:
        res = run_variant(rows, d, prod)
        err = lambda k: _m(abs(r[k] - m[k]) for r, m in res)  # noqa: E731
        L.append(f"| {label} | {err('qoe'):.3f} | {err('avg_bitrate_kbps'):.0f} | {err('rebuffer_time_s'):.2f} | "
                 f"{err('switch_count'):.1f} | {err('latency_mean_s'):.2f} |")
        per_algo[label] = res
    algos = list(dict.fromkeys(r["algorithm"] for r in rows))
    for label in (VARIANTS[0][0], VARIANTS[5][0]):
        res = per_algo[label]
        L += ["", f"Per algorithm, variant \"{label}\" (real / simulated):", "",
              "| Algorithm | QoE | Bitrate kbps | Stall s | Switches |", "|---|---|---|---|---|"]
        for a in algos:
            g = [(r, m) for r, m in res if r["algorithm"] == a]
            L.append(f"| {a} | {_m(r['qoe'] for r, _ in g):.2f} / {_m(m['qoe'] for _, m in g):.2f} | "
                     f"{_m(r['avg_bitrate_kbps'] for r, _ in g):.0f} / {_m(m['avg_bitrate_kbps'] for _, m in g):.0f} | "
                     f"{_m(r['rebuffer_time_s'] for r, _ in g):.2f} / {_m(m['rebuffer_time_s'] for _, m in g):.2f} | "
                     f"{_m(r['switch_count'] for r, _ in g):.1f} / {_m(m['switch_count'] for _, m in g):.1f} |")

    snaps, cells = mechanisms(rows)
    L += ["", "## 3. Where the extra delay comes from", "",
          "Live-edge downloads (requested before the segment existed) on the networks without loss or a "
          "competing flow. Each is compared with its physical minimum: every chunk leaves the server when it "
          "exists, is serialised at the link rate and arrives one RTT later. The testbed adds the whole RTT on "
          "the data direction (netem on the server's egress), so data takes a full RTT to arrive and ACKs "
          "return at once. The server's TCP_INFO snapshots, taken when the request arrives and just before "
          "it writes its 96-byte trailer, show the congestion window and the packets in flight.", "",
          "Window snapshots (medians), packets:", "",
          "| Network | Quality | Downloads | Chunk | Window at request | Window at trailer | In flight at trailer "
          "| Window restarted |", "|---|---|---|---|---|---|---|---|"]
    for (net, q), xs in snaps:
        if len(xs) < 20:
            continue
        L.append(f"| {net} | q{q} | {len(xs)} | {st.median(x[0] for x in xs):.0f} | "
                 f"{st.median(x[1] for x in xs):.0f} | {st.median(x[2] for x in xs):.0f} | "
                 f"{st.median(x[3] for x in xs):.0f} | {100 * sum(x[4] for x in xs) / len(xs):.0f}% |")
    L += ["", "*Window restarted*: the window fell to 12 packets or fewer (Linux's initial window is 10) from 16 "
          "or more at the request, with no loss on these networks: slow start restarted after the connection "
          "sat idle longer than its retransmission timeout.", "",
          "Real end − physical end, in RTTs, by what the snapshots show. *Chunk sent*: the whole last chunk "
          "was in flight when the trailer was written, so the trailer went out as a separate small packet; "
          "*queued*: part of the chunk was still waiting for the window, and the trailer joined it.", "",
          "| RTT | Window restarted | Last chunk | Downloads | 25th pct | Median | 75th pct |",
          "|---|---|---|---|---|---|---|"]
    for (rtt, restarted, out), xs in sorted(cells.items()):
        if len(xs) < 20:
            continue
        xs = sorted(xs)
        n = len(xs)
        L.append(f"| {rtt * 1000:.0f} ms | {'yes' if restarted else 'no'} | {'sent' if out else 'queued'} | {n} | "
                 f"{xs[n // 4]:+.2f} | {st.median(xs):+.2f} | {xs[3 * n // 4]:+.2f} |")
    return "\n".join(L) + "\n"


def main() -> None:
    OUT.write_text(report())
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
