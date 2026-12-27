"""Real-TCP check of the three rules added last: PIA, dash.js L2A and LoL+.

    .venv/bin/python -m abrbench.packet.control_report

Reads results/packet_control.jsonl (the "control" suite of abrbench.packet.run):

* VOD, on the http/1.1 sample with seeds 0 and 1. The other algorithms' real
  sessions on the same cases are the Cubic side of the BBR runs
  (results/packet_bbr.jsonl for seed 0, packet_bbr_extra.jsonl for seed 1), so
  the new rules can be ranked among all of them, real and simulated.
* Low-latency live (2 s segments in 0.5 s chunks, 3 s target), on eight networks with three
  reference rules (throughput, RobustMPC, the dash.js hybrid).

Every session is compared with the simulator on the same case and seed.
Writes results/packet_control.md.
"""

from __future__ import annotations

import statistics as st
from collections import defaultdict
from pathlib import Path

from abrbench import SIM_VERSION as V
from abrbench.packet.compare import load
from abrbench.report import kendall_tau

ROOT = Path(__file__).resolve().parents[2]
CONTROL = ROOT / "results/packet_control.jsonl"
VOD_OTHERS = [ROOT / "results/packet_bbr.jsonl", ROOT / "results/packet_bbr_extra.jsonl"]
OUT = ROOT / "results/packet_control.md"
NEW = ("pia", "dashjs-l2a", "dashjs-lolp")


def _m(xs) -> float:
    xs = [x for x in xs if x is not None]
    return st.mean(xs) if xs else float("nan")


def _ranks(group: list[dict], key) -> dict[str, float]:
    """Mean rank (1 = best QoE, ties averaged) of each algorithm in one case."""
    vals = sorted(key(r) for r in group)[::-1]
    out = {}
    for r in group:
        pos = [i + 1 for i, v in enumerate(vals) if v == key(r)]
        out[r["algorithm"]] = sum(pos) / len(pos)
    return out


def _tau(group: list[dict]) -> float:
    real = [r["algorithm"] for r in sorted(group, key=lambda r: -r["qoe"])]
    sim = [r["algorithm"] for r in sorted(group, key=lambda r: -r["sim"]["qoe"])]
    return kendall_tau(real, sim)


def _table(rows: list[dict], cases: dict, algos: list[str], latency: bool) -> list[str]:
    head = "| Algorithm | Sessions | QoE real / sim | Bitrate kbps real / sim | Stall s real / sim | Switches real / sim |"
    sep = "|---|---|---|---|---|---|"
    if latency:
        head += " Latency s real / sim |"
        sep += "---|"
    head += " Mean rank real / sim |"
    sep += "---|"
    L = [head, sep]
    rr, rs = defaultdict(list), defaultdict(list)
    for g in cases.values():
        for a, v in _ranks(g, lambda r: r["qoe"]).items():
            rr[a].append(v)
        for a, v in _ranks(g, lambda r: r["sim"]["qoe"]).items():
            rs[a].append(v)
    for a in algos:
        g = [r for r in rows if r["algorithm"] == a]
        if not g:
            continue
        line = (f"| {a} | {len(g)} | {_m(r['qoe'] for r in g):.2f} / {_m(r['sim']['qoe'] for r in g):.2f} | "
                f"{_m(r['avg_bitrate_kbps'] for r in g):.0f} / {_m(r['sim']['avg_bitrate_kbps'] for r in g):.0f} | "
                f"{_m(r['rebuffer_time_s'] for r in g):.2f} / {_m(r['sim']['rebuffer_time_s'] for r in g):.2f} | "
                f"{_m(r['switch_count'] for r in g):.1f} / {_m(r['sim']['switch_count'] for r in g):.1f} |")
        if latency:
            line += (f" {_m(r.get('latency_mean_s') for r in g):.2f} / "
                     f"{_m(r['sim'].get('latency_mean_s') for r in g):.2f} |")
        line += f" {_m(rr[a]):.1f} / {_m(rs[a]):.1f} |"
        L.append(line)
    return L


def _per_network(cases: dict, algos: list[str]) -> list[str]:
    nets = list(dict.fromkeys(k[0] for k in cases))
    L = ["| Network | " + " | ".join(f"{a} real / sim" for a in algos) + " | Rank tau |",
         "|---|" + "---|" * len(algos) + "---|"]
    for n in nets:
        gs = [g for k, g in cases.items() if k[0] == n]
        cells = []
        for a in algos:
            rs = [r for g in gs for r in g if r["algorithm"] == a]
            cells.append(f"{_m(r['qoe'] for r in rs):.2f} / {_m(r['sim']['qoe'] for r in rs):.2f}" if rs else "–")
        L.append(f"| {n} | " + " | ".join(cells) + f" | {_m(_tau(g) for g in gs if len(g) >= 3):+.2f} |")
    return L


def _err(rows, k):
    return _m(abs(r[k] - r["sim"][k]) for r in rows)


def report() -> str:
    rows = load(CONTROL)
    ll = [r for r in rows if r.get("mode") == "ll_live"]
    vod = [r for r in rows if r.get("mode", "vod") == "vod"]
    keys = {(r["network"], r["seed"]) for r in vod}
    others = [r for p in VOD_OTHERS if p.exists() for r in load(p)
              if r["protocol"] == "http/1.1" and (r["network"], r["seed"]) in keys]
    vod_all = vod + others
    vod_cases, ll_cases = defaultdict(list), defaultdict(list)
    for r in vod_all:
        vod_cases[(r["network"], r["seed"])].append(r)
    for r in ll:
        ll_cases[(r["network"], r["seed"])].append(r)
    vod_algos = list(dict.fromkeys([r["algorithm"] for r in others] + list(NEW)))
    ll_algos = list(dict.fromkeys(r["algorithm"] for r in ll))

    L = ["# PIA, L2A and LoL+ on real TCP", "",
         f"Generated by `abrbench.packet.control_report` from {CONTROL.relative_to(ROOT)}. "
         f"Every session is compared with simulator {V} on the same case and seed. "
         "None of these sessions was used to fit the simulator.", "",
         "## Accuracy", "",
         "| Set | Sessions | QoE error | Bitrate error (kbps) | Stall error (s) | Rank tau |",
         "|---|---|---|---|---|---|"]
    for name, rs, cs in (("VOD, new rules", vod, None), ("VOD, all 11 algorithms", vod_all, vod_cases),
                         ("Low-latency live", ll, ll_cases)):
        tau = f"{_m(_tau(g) for g in cs.values() if len(g) >= 3):+.2f}" if cs else "–"
        L.append(f"| {name} | {len(rs)} | {_err(rs, 'qoe'):.2f} | {_err(rs, 'avg_bitrate_kbps'):.0f} | "
                 f"{_err(rs, 'rebuffer_time_s'):.2f} | {tau} |")

    L += ["", "## VOD", "",
          "The new rules next to the eight algorithms of the BBR runs (Cubic side) on the same cases: "
          f"{len(keys)} cases (11 networks × 2 seeds). Mean rank is among all {len(vod_algos)}.", ""]
    L += _table(vod_all, vod_cases, vod_algos, latency=False)
    L += ["", "QoE per network, the new rules (real / simulated):", ""]
    L += _per_network(vod_cases, list(NEW))

    L += ["", "## Low-latency live", "",
          "One HTTP/1.1 request per 2 s segment; the server releases each 0.5 s chunk when it would exist "
          "at the live edge, and the client reads it as it arrives. Target latency 3 s. "
          f"Mean rank is among the {len(ll_algos)}.", ""]
    L += _table(ll, ll_cases, ll_algos, latency=True)
    L += ["", "QoE per network (real / simulated):", ""]
    L += _per_network(ll_cases, ll_algos)
    late = max((r.get("control_late_max_ms", 0) for r in rows), default=0)
    L += ["", f"Emulation timing: at most {late:.0f} ms late. {len(rows)} sessions."]
    return "\n".join(L) + "\n"


def main() -> None:
    OUT.write_text(report())
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
