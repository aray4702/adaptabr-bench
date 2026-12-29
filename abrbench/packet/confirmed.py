"""What the real sessions confirm: each algorithm against RobustMPC on real TCP and QUIC.

    .venv/bin/python -m abrbench.packet.confirmed

The evaluation policy (project.md, RESULTS.md "Evidence"): the simulator gives
breadth; a result counts once real sessions confirm it. This module reads every
packet-level session (real TCP and QUIC through emulated links, results/packet_*.jsonl)
and writes results/confirmed.md:

1. For each algorithm, the QoE difference from RobustMPC on the same real
   session instance (same mode, network, protocol, CDN case and seed: the
   emulated conditions are then identical, whichever suite ran them; several
   real runs of one algorithm on one instance are averaged),
   with a 95% confidence interval, next to the simulator's difference on the
   same instances. RobustMPC runs in every suite, so it is the common reference.
2. Whether the simulator gets the sign of each difference right.
3. The learned algorithms' difference from RobustMPC on network types seen
   and not seen in training (abrbench/splits.py).
4. Conditions: the QoE change a CDN case, losing keep-alive, HTTP/3 or BBR
   causes, against the same algorithm, network and seed with an all-hit CDN
   over HTTP/1.1 (Cubic), real and simulated.

The learned algorithms in these sessions are the versions the testbed ran
(fugu_lite@1 and the models in models/sim010/), not the published ones.
"""

from __future__ import annotations

import json
import math
import statistics as st
from collections import defaultdict
from pathlib import Path

from abrbench import SIM_VERSION
from abrbench.packet.compare import simulate
from abrbench.scenarios import NETWORKS
from abrbench.splits import IN_DISTRIBUTION

ROOT = Path(__file__).resolve().parents[2]
SUITES = ["packet_raw", "packet_extra", "packet_control", "packet_cdn", "packet_bbr", "packet_bbr_extra"]
OUT = ROOT / "results/confirmed.md"
REF = "robust_mpc"
OLDER = {"fugu_lite": "fugu_lite@1, 0.1.0 model", "pensieve": "0.1.0 model"}
# t quantiles (two-sided 95%) for small samples; 1.96 beyond the table
T95 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26, 10: 2.23,
       12: 2.18, 15: 2.13, 20: 2.09, 25: 2.06, 30: 2.04, 40: 2.02, 60: 2.00, 120: 1.98}


def _t(df: int) -> float:
    for k in sorted(T95):
        if df <= k:
            return T95[k]
    return 1.96


def ci(xs: list[float]) -> tuple[float, float]:
    """Mean and half-width of its 95% confidence interval."""
    m = st.mean(xs)
    if len(xs) < 2:
        return m, float("nan")
    return m, _t(len(xs) - 1) * st.stdev(xs) / math.sqrt(len(xs))


def load() -> list[dict]:
    rows = []
    for suite in SUITES:
        path = ROOT / f"results/{suite}.jsonl"
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if "error" in r:
                continue
            r["suite"] = suite
            r["mode"] = r.get("mode", "vod")
            rows.append(r)
    return rows


def instance(r: dict) -> tuple:
    return (r["mode"], r["network"], r["protocol"], r.get("cdn", "all_hit"), r["seed"])


def pairs(rows: list[dict]) -> dict[tuple[str, str], list[tuple[float, float]]]:
    """(mode, algorithm) -> [(real diff, simulated diff)] against RobustMPC on the same instance."""
    by = defaultdict(lambda: defaultdict(list))
    for r in rows:
        by[instance(r)][r["algorithm"]].append((r["qoe"], r["sim"]["qoe"]))
    out = defaultdict(list)
    for key, algos in by.items():
        if REF not in algos:
            continue
        ref_real, ref_sim = (st.mean(x[i] for x in algos[REF]) for i in (0, 1))
        for a, runs in algos.items():
            if a == REF:
                continue
            real, sim = (st.mean(x[i] for x in runs) for i in (0, 1))
            out[(key[0], a)].append((real - ref_real, sim - ref_sim))
    return out


BASE_PROTOCOL, BASE_CDN = "http/1.1", "all_hit"


def conditions(rows: list[dict]) -> dict[tuple[str, str], list[tuple[str, float, float]]]:
    """(dimension, value) -> [(network, real change, simulated change)] against the same algorithm,
    network and seed with an all-hit CDN over HTTP/1.1."""
    runs = defaultdict(list)
    for r in rows:
        if r["mode"] != "vod":
            continue
        runs[(r["network"], r["protocol"], r.get("cdn", BASE_CDN), r["seed"], r["algorithm"])].append(
            (r["qoe"], r["sim"]["qoe"]))
    mean = {k: tuple(st.mean(x[i] for x in v) for i in (0, 1)) for k, v in runs.items()}
    out = defaultdict(list)
    for (net, proto, cdn, seed, algo), (real, sim) in mean.items():
        if (proto, cdn) == (BASE_PROTOCOL, BASE_CDN):
            continue
        if cdn != BASE_CDN and proto != BASE_PROTOCOL:
            continue  # one factor at a time
        base = mean.get((net, BASE_PROTOCOL, BASE_CDN, seed, algo))
        if base is None:
            continue
        key = ("CDN", cdn) if cdn != BASE_CDN else ("Protocol", proto)
        out[key].append((net, real - base[0], sim - base[1]))
    return out


def verdict(m: float, h: float) -> str:
    if math.isnan(h):
        return "too few"
    if m - h > 0:
        return "better"
    if m + h < 0:
        return "worse"
    return "no clear difference"


def report() -> str:
    rows = load()
    for r in rows:
        r["sim"] = simulate(r)
    pr = pairs(rows)
    seen = {n for n, sc in NETWORKS.items() if sc.category in IN_DISTRIBUTION}
    modes = {"vod": "VOD", "ll_live": "Low-latency live"}
    L = ["# What the real sessions confirm", "",
         f"Generated by `abrbench.packet.confirmed` from {len(rows)} packet-level sessions (real TCP and QUIC "
         f"through emulated links; {', '.join(f'results/{s}.jsonl' for s in SUITES)}), simulator {SIM_VERSION}.",
         "",
         "Each row: the algorithm's QoE minus RobustMPC's on the same real session instance (same network, "
         "protocol, CDN case and seed, so the emulated conditions are identical; repeated real runs averaged), "
         "mean over instances with a 95% confidence interval. *Verdict* is the real result: "
         "better or worse than RobustMPC when the interval excludes zero. *Simulator* is the same difference "
         "predicted by the simulator for the same instances; *sign agrees* is the share of instances where it "
         "has the real difference's sign.", "",
         "Learned algorithms ran in the versions the testbed used, not the published ones: "
         + "; ".join(f"{a}: {v}" for a, v in OLDER.items()) + ".", ""]
    for mode, title in modes.items():
        items = sorted(((a, v) for (m, a), v in pr.items() if m == mode), key=lambda x: -st.mean(d for d, _ in x[1]))
        if not items:
            continue
        L += [f"## {title}", "",
              "| Algorithm | Instances | Real − RobustMPC | Verdict | Simulator − RobustMPC | Sign agrees |",
              "|---|---|---|---|---|---|"]
        for a, v in items:
            m, h = ci([d for d, _ in v])
            sm, sh = ci([s for _, s in v])
            agree = sum((d > 0) == (s > 0) for d, s in v) / len(v)
            name = f"{a} ({OLDER[a]})" if a in OLDER else a
            L.append(f"| {name} | {len(v)} | {m:+.2f} ± {h:.2f} | {verdict(m, h)} | {sm:+.2f} ± {sh:.2f} | "
                     f"{100 * agree:.0f}% |")
        L.append("")

    L += ["## Learned algorithms on seen and unseen network types (VOD)", "",
          "Difference from RobustMPC, real (simulated), on network types the learned algorithms trained on and "
          "on those they never saw. Older versions, as above.", "",
          "| Algorithm | Seen: instances | Seen: real − RobustMPC | Unseen: instances | Unseen: real − RobustMPC |",
          "|---|---|---|---|---|"]
    by_net = defaultdict(list)
    for r in rows:
        if r["mode"] == "vod":
            by_net[(r["network"], r["protocol"], r.get("cdn", BASE_CDN), r["seed"])].append(r)
    for a in OLDER:
        cell = {True: [], False: []}
        for (net, *_), rs in by_net.items():
            mine = [r for r in rs if r["algorithm"] == a]
            ref = [r for r in rs if r["algorithm"] == REF]
            if mine and ref:
                cell[net in seen].append((st.mean(r["qoe"] for r in mine) - st.mean(r["qoe"] for r in ref),
                                          st.mean(r["sim"]["qoe"] for r in mine)
                                          - st.mean(r["sim"]["qoe"] for r in ref)))
        parts = []
        for flag in (True, False):
            v = cell[flag]
            m, h = ci([d for d, _ in v])
            sm, _ = ci([x for _, x in v])
            parts += [str(len(v)), f"{m:+.2f} ± {h:.2f}, {verdict(m, h)} ({sm:+.2f})"]
        L.append(f"| {a} | " + " | ".join(parts) + " |")

    L += ["", "## Conditions (VOD)", "",
          "QoE change caused by one condition, against the same algorithm, network and seed with an all-hit CDN "
          "over HTTP/1.1 (Cubic), averaged over algorithms and instances. *Long RTT* rows: GEO satellite and the "
          "200 ms path only.", "",
          "| Condition | Pairs | Real change | Verdict | Simulated change | Long RTT: real | Long RTT: simulated |",
          "|---|---|---|---|---|---|---|"]
    longrtt = {"geo_satellite", "geo_loss_1pct", "rtt_200ms"}
    for (dim, val), v in sorted(conditions(rows).items()):
        m, h = ci([d for _, d, _ in v])
        sm, sh = ci([x for _, _, x in v])
        lr = [(d, x) for n, d, x in v if n in longrtt]
        lr_real = f"{ci([d for d, _ in lr])[0]:+.2f} ({len(lr)})" if lr else "–"
        lr_sim = f"{ci([x for _, x in lr])[0]:+.2f}" if lr else "–"
        L.append(f"| {dim}: {val} | {len(v)} | {m:+.2f} ± {h:.2f} | {verdict(m, h)} | {sm:+.2f} ± {sh:.2f} | "
                 f"{lr_real} | {lr_sim} |")
    return "\n".join(L) + "\n"


def main() -> None:
    OUT.write_text(report())
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
