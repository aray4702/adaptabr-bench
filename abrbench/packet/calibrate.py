"""Calibrate the simulator's transport model against the packet-level sessions.

Every real download in the packet-level results has a known start (first
byte), size and duration, on a network the simulator can rebuild exactly. So
each one can be compared with the time the simulator's transport model
predicts for the same bytes at the same moment, independently of the ABR
algorithm that chose them.

    .venv/bin/python -m abrbench.packet.calibrate fit      # -> results/calibration.json
    .venv/bin/python -m abrbench.packet.calibrate report   # -> results/calibration.md, .png

Sessions are split in two halves by a hash of their key. Parameters are fitted
on one half, and errors are reported on the other. Some conditions are never
used for fitting (HELD_OUT_NETWORKS and the first segment of every session),
to test whether the mechanisms carry over.

`fit` picks each parameter so the median ratio real / predicted is 1 on the
conditions it describes, in this order: efficiency, loss response, reordering,
Cubic's window ceiling, fresh-connection loss gain, timeout backoff, competing
share and queueing delay. `report` uses the CALIBRATED set in
abrbench/sim/transport.py, which must equal results/calibration.json.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics as st
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from abrbench.scenarios import NETWORKS, _windows, protocol_for
from abrbench.sim.transport import CALIBRATED, LEGACY, TransferCaps, TransportFit

ROOT = Path(__file__).resolve().parents[2]
FILES = {"tcp": "results/packet_raw.jsonl", "bbr": "results/packet_bbr.jsonl",
         "fugu-collect": "results/fugu_insitu_collect.jsonl", "fugu-eval": "results/fugu_insitu_eval.jsonl"}
# Measured after the first calibration (0.3.0): only GEO satellite + 1% loss is
# used, to fit how Cubic's loss response scales with RTT (0.3.1); half of its
# sessions fit it, the other half test it.
LONG_LOSS_FILES = {"extra": "results/packet_extra.jsonl", "bbr-extra": "results/packet_bbr_extra.jsonl"}
LONG_LOSS_NETWORK = "geo_loss_1pct"
OUT_JSON = ROOT / "results/calibration.json"
OUT_MD = ROOT / "results/calibration.md"
OUT_PNG = ROOT / "results/calibration.png"
HELD_OUT_NETWORKS = {"loss_bursty", "outage_long", "real_4g", "rtt_200ms", "oscillation", "ramp_down",
                     "step_up", "rtt_jitter"}
CLEAN = {"markov", "step_drop", "outage_short", "outage_recurring"}
MIN_BYTES = 20_000


@dataclass
class Seg:
    key: tuple
    half: int  # 0 = fit, 1 = test
    src: str
    proto: str
    transport: str
    keep_alive: bool
    network: str
    seed: int
    index: int
    t_req: float
    ttfb: float
    start: float
    size: float
    real: float
    net: object
    outage_s: float = 0.0  # zero-bandwidth time during the download
    competing: str = ""  # "", "shallow" or "deep": inside a window for the whole download

    @property
    def fresh(self) -> bool:
        return self.index == 0 or not self.keep_alive


def _half(key: tuple) -> int:
    return hashlib.md5(repr(key).encode()).digest()[0] % 2


def _zero_time(net, a: float, b: float) -> float:
    out, x = 0.0, a
    while x < b:
        bw, e = net.trace.piece_at(x)
        e = min(max(e, x + 1e-9), b)
        if bw <= 0:
            out += e - x
        x = e
    return out


def load_segments(files: dict | None = None) -> list[Seg]:
    nets: dict = {}
    segs = []
    for src, rel in (files or FILES).items():
        for line in (ROOT / rel).read_text().splitlines():
            r = json.loads(line)
            if "error" in r:
                continue
            key = (src, r["protocol"], r["network"], r["algorithm"], r["seed"], r.get("fugu_model", ""))
            nk = (r["network"], r["seed"])
            if nk not in nets:
                nets[nk] = NETWORKS[r["network"]].build(r["seed"])
            net = nets[nk]
            proto = protocol_for(r["protocol"])
            wins = _windows(f"congestion/{r['seed']}") if r["network"] in ("competing_flow", "bufferbloat") else []
            for i, (_q, t, ttfb, tr, size, _buf, flag) in enumerate(r["segments"]):
                if flag or tr <= 0.02 or size < MIN_BYTES:
                    continue
                start = t + ttfb
                comp = ""
                if wins and any(a <= start and start + tr <= b for a, b in wins):
                    comp = "deep" if r["network"] == "bufferbloat" else "shallow"
                elif wins and any(a < start + tr and start < b for a, b in wins):
                    continue  # partly inside a window: neither condition
                segs.append(Seg(key, _half(key), src, r["protocol"], proto.transport, proto.keep_alive,
                                r["network"], r["seed"], i, t, ttfb, start, size, tr, net,
                                _zero_time(net, start, start + tr), comp))
    return segs


def predict(s: Seg, fits: dict[str, TransportFit]) -> float:
    fit = fits[s.transport]
    net = s.net
    rtt = net.base_rtt_at(s.t_req) + net.queue_delay_at(s.t_req) * fit.queue_seen_deep
    caps = TransferCaps(fit, net, s.start, rtt, s.fresh)
    return net.transfer_end(s.start, s.size, caps) - s.start


def log_err(segs: list[Seg], fits) -> list[float]:
    return [math.log(s.real / predict(s, fits)) for s in segs]


def bias(segs, fits) -> float:
    return st.median(log_err(segs, fits)) if segs else 0.0


def solve(segs, fits, transport: str, field: str, lo: float, hi: float, iters: int = 40) -> float:
    """Value of `field` in [lo, hi] that makes the median log ratio zero (bisection)."""
    def f(x):
        return bias(segs, {**fits, transport: replace(fits[transport], **{field: x})})
    flo, fhi = f(lo), f(hi)
    if flo * fhi > 0:
        return lo if abs(flo) < abs(fhi) else hi
    for _ in range(iters):
        mid = (lo + hi) / 2
        fm = f(mid)
        if fm * flo > 0:
            lo, flo = mid, fm
        else:
            hi = mid
    return (lo + hi) / 2


def select(segs, half=0, transport=None, networks=None, fresh=None, keep_alive=True, competing="", outage=False):
    out = []
    for s in segs:
        if half is not None and s.half != half:
            continue
        if transport and s.transport != transport:
            continue
        if networks and s.network not in networks:
            continue
        if fresh is not None and s.fresh != fresh:
            continue
        if keep_alive is not None and s.keep_alive != keep_alive:
            continue
        if competing is not None and s.competing != competing:
            continue
        if outage is not None and (s.outage_s > 0.5) != outage:
            continue
        out.append(s)
    return out


def long_loss_segments() -> list[Seg]:
    return [s for s in load_segments(LONG_LOSS_FILES) if s.network == LONG_LOSS_NETWORK]


def fit_all(segs: list[Seg]) -> tuple[dict[str, TransportFit], list[dict]]:
    """Fit every parameter on the fit half. Returns the fits and a log of what was used."""
    base = TransportFit("x", ramp=True, rto=True, mss=1448.0)
    fits = {"tcp-cubic": replace(base, name="tcp-cubic"),
            "tcp-bbr": replace(base, name="tcp-bbr", loss_a=None, share_shallow=0.5, share_deep=0.5),
            "quic-cubic": replace(base, name="quic-cubic", mss=1200.0)}
    log = []

    def note(transport, field, data, value):
        log.append({"transport": transport, "parameter": field, "segments": len(data),
                    "networks": sorted({s.network for s in data}), "value": value})

    # 1. Efficiency on clean paths (no loss, reordering, competition or outage; not the first segment).
    for tp in fits:
        data = select(segs, transport=tp, networks=CLEAN, fresh=False)
        v = solve(data, fits, tp, "efficiency", 0.7, 1.0)
        fits[tp] = replace(fits[tp], efficiency=round(v, 3))
        note(tp, "efficiency", data, fits[tp].efficiency)
    # 2. Loss response of Cubic over TCP: exponent b and constant a, from 1% and 3% loss.
    d1 = select(segs, transport="tcp-cubic", networks={"loss_1pct"}, fresh=False)
    d3 = select(segs, transport="tcp-cubic", networks={"loss_3pct"}, fresh=False)
    best = None
    for b100 in range(30, 101):
        b = b100 / 100
        trial = {**fits, "tcp-cubic": replace(fits["tcp-cubic"], loss_b=b)}
        a = solve(d1, trial, "tcp-cubic", "loss_a", 0.05, 5.0, iters=30)
        trial["tcp-cubic"] = replace(trial["tcp-cubic"], loss_a=a)
        err = abs(bias(d3, trial))
        if best is None or err < best[0]:
            best = (err, a, b)
    fits["tcp-cubic"] = replace(fits["tcp-cubic"], loss_a=round(best[1], 3), loss_b=best[2])
    note("tcp-cubic", "loss_b", d1 + d3, best[2])
    note("tcp-cubic", "loss_a", d1 + d3, fits["tcp-cubic"].loss_a)
    # QUIC (aioquic): same exponent, its own constant, from 1% loss.
    fits["quic-cubic"] = replace(fits["quic-cubic"], loss_b=best[2])
    dq = select(segs, transport="quic-cubic", networks={"loss_1pct"}, fresh=False)
    fits["quic-cubic"] = replace(fits["quic-cubic"],
                                 loss_a=round(solve(dq, fits, "quic-cubic", "loss_a", 0.05, 5.0), 3))
    note("quic-cubic", "loss_a", dq, fits["quic-cubic"].loss_a)
    # 2b. How the loss response scales with RTT: the exponent of 1 / RTT, from
    # GEO satellite + 1% loss (600 ms); applied to QUIC too (not measured there).
    dg = select(long_loss_segments(), transport="tcp-cubic", fresh=False)
    c = round(solve(dg, fits, "tcp-cubic", "loss_rtt_exp", 0.0, 1.5), 2)
    fits["tcp-cubic"] = replace(fits["tcp-cubic"], loss_rtt_exp=c)
    fits["quic-cubic"] = replace(fits["quic-cubic"], loss_rtt_exp=c)
    note("tcp-cubic, quic-cubic", "loss_rtt_exp", dg, c)
    # 3. Reordering as extra loss.
    for tp in fits:
        data = select(segs, transport=tp, networks={"reorder_5pct"}, fresh=False)
        v = solve(data, fits, tp, "reorder_loss", 0.0, 19.9)
        fits[tp] = replace(fits[tp], reorder_loss=round(v, 2))
        note(tp, "reorder_loss", data, fits[tp].reorder_loss)
    # 4. Cubic's window ceiling (TCP), from the GEO satellite path.
    data = select(segs, transport="tcp-cubic", networks={"geo_satellite"}, fresh=False)
    fits["tcp-cubic"] = replace(fits["tcp-cubic"], ceiling_pkts=float(round(
        solve(data, fits, "tcp-cubic", "ceiling_pkts", 20.0, 2000.0))))
    note("tcp-cubic", "ceiling_pkts", data, fits["tcp-cubic"].ceiling_pkts)
    # 5. A fresh connection under loss (a new TCP connection per request, 1% loss).
    data = select(segs, transport="tcp-cubic", networks={"loss_1pct"}, keep_alive=False)
    fits["tcp-cubic"] = replace(fits["tcp-cubic"], fresh_loss_gain=round(
        solve(data, fits, "tcp-cubic", "fresh_loss_gain", 1.0, 5.0), 2))
    note("tcp-cubic", "fresh_loss_gain", data, fits["tcp-cubic"].fresh_loss_gain)
    # 6. Timeout backoff after outages: one value for TCP (same kernel timer), grid search.
    data = select(segs, transport=None, networks={"outage_short", "outage_recurring"}, outage=True)
    data = [s for s in data if s.transport.startswith("tcp")]
    best = None
    for x100 in range(0, 101):
        x = x100 / 100
        trial = {tp: replace(f, rto_extra_s=x) for tp, f in fits.items()}
        err = st.median(abs(e) for e in log_err(data, trial))
        if best is None or err < best[0] - 1e-12:
            best = (err, x)
    fits = {tp: replace(f, rto_extra_s=best[1]) for tp, f in fits.items()}
    note("tcp-cubic, tcp-bbr", "rto_extra_s", data, best[1])
    # 7. Share of the link against one bulk Cubic flow, and the queueing delay requests see.
    for tp in ("tcp-cubic", "tcp-bbr"):
        for depth in ("shallow", "deep"):
            data = select(segs, transport=tp, networks={"competing_flow", "bufferbloat"}, fresh=False,
                          competing=depth)
            field = f"share_{depth}"
            fits[tp] = replace(fits[tp], **{field: round(solve(data, fits, tp, field, 0.1, 1.0), 2)})
            note(tp, field, data, getattr(fits[tp], field))
        data = select(segs, transport=tp, networks={"bufferbloat"}, competing="deep")
        q = st.median((s.ttfb - s.net.base_rtt_at(s.t_req)) / 0.4 for s in data)
        fits[tp] = replace(fits[tp], queue_seen_deep=round(max(0.0, q), 2))
        note(tp, "queue_seen_deep", data, fits[tp].queue_seen_deep)
    # QUIC was not measured under competition: Cubic over TCP's values.
    c = fits["tcp-cubic"]
    fits["quic-cubic"] = replace(fits["quic-cubic"], share_shallow=c.share_shallow, share_deep=c.share_deep,
                                 queue_seen_deep=c.queue_seen_deep)
    return fits, log


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _err_pct(errs: list[float]) -> float:
    return (math.exp(st.median(abs(e) for e in errs)) - 1) * 100


def _ratio(errs: list[float]) -> float:
    return math.exp(st.median(errs))


def _session_rows(half: int):
    """Packet-level sessions the simulator can replay (not full Fugu), in the given half."""
    from abrbench.packet.client import packet_algorithms
    names = {a.label.split("@")[0] for a in packet_algorithms()}
    out = []
    for src, rel in FILES.items():
        for line in (ROOT / rel).read_text().splitlines():
            r = json.loads(line)
            if "error" in r or r["algorithm"] not in names:
                continue
            key = (src, r["protocol"], r["network"], r["algorithm"], r["seed"], r.get("fugu_model", ""))
            if _half(key) == half:
                out.append(r)
    return out


def build_report() -> str:
    from abrbench.packet.compare import simulate
    from abrbench.sim import transport

    fitted = json.loads(OUT_JSON.read_text())
    for tp, params in fitted["fits"].items():
        cal = asdict(CALIBRATED[tp])
        diff = {k: (v, cal[k]) for k, v in params.items() if cal.get(k) != v}
        if diff:
            raise SystemExit(f"transport.CALIBRATED[{tp!r}] differs from {OUT_JSON.name}: {diff}")
    segs = load_segments()
    test = [s for s in segs if s.half == 1]
    legacy = dict(LEGACY)
    cal = dict(CALIBRATED)

    L = ["# Calibrating the simulator's transport model", "",
         "Generated by `abrbench/packet/calibrate.py` from the packet-level sessions "
         "(results/packet_raw.jsonl, packet_bbr.jsonl, fugu_insitu_collect.jsonl, fugu_insitu_eval.jsonl).", "",
         f"{len(segs)} real downloads from {len({s.key for s in segs})} sessions "
         f"({len({s.key for s in segs if s.half == 0})} for fitting, {len({s.key for s in segs if s.half == 1})} held out). "
         "Each download is compared with the time the simulator predicts for the same bytes, from the same moment, "
         "on the same network. Error = median of |log(real / predicted)|, shown as a percentage; "
         "ratio = median real / predicted (above 1: the simulator is too fast).", ""]

    # Parameters
    L += ["## Fitted parameters", "",
         "| Transport | Parameter | Value | Fitted on (fit half) | Downloads |", "|---|---|---|---|---|"]
    for row in fitted["log"]:
        L.append(f"| {row['transport']} | `{row['parameter']}` | {row['value']} | {', '.join(row['networks'])} "
                 f"| {row['segments']} |")
    L += ["", "Not fitted: slow start (10-packet initial window, doubling every RTT, from a 1-packet window after a "
          "timeout), the 200 ms minimum timeout, BBR's behaviour over QUIC (aioquic has no BBR), and QUIC under "
          "competing traffic (TCP Cubic's values).", ""]

    # Held-out half, per condition
    groups: dict[tuple, list[Seg]] = {}
    for s in test:
        cond = s.network + (" (in window)" if s.competing else "") + (" (outage)" if s.outage_s > 0.5 else "")
        groups.setdefault((s.proto, cond, "first" if s.index == 0 else "later"), []).append(s)
    L += ["## Held-out half: per condition", "",
          "Rows marked * are conditions never used for fitting (held-out networks, or first segments).", "",
          "| Protocol | Network | Segment | n | Error 0.2.0 | Error calibrated | Ratio 0.2.0 | Ratio calibrated |",
          "|---|---|---|---|---|---|---|---|"]
    rows_for_chart = []
    tot_old, tot_new, ho_old, ho_new = [], [], [], []
    for k in sorted(groups):
        g = groups[k]
        if len(g) < 5:
            continue
        eo, en = log_err(g, legacy), log_err(g, cal)
        tot_old += eo
        tot_new += en
        held = k[1].split(" ")[0] in HELD_OUT_NETWORKS or k[2] == "first"
        if held:
            ho_old += eo
            ho_new += en
        L.append(f"| {k[0]} | {k[1]}{' *' if held else ''} | {k[2]} | {len(g)} | {_err_pct(eo):.0f}% | "
                 f"{_err_pct(en):.0f}% | {_ratio(eo):.2f} | {_ratio(en):.2f} |")
        if k[2] == "later":
            rows_for_chart.append((f"{k[0]} · {k[1]}", _err_pct(eo), _err_pct(en)))
    p90 = lambda xs: (math.exp(_q(xs, .9)) - 1) * 100
    L += ["", f"All held-out downloads: median error {_err_pct(tot_old):.0f}% with 0.2.0, {_err_pct(tot_new):.0f}% "
          f"calibrated; 90th percentile {p90(tot_old):.0f}% → {p90(tot_new):.0f}%. Conditions never used for "
          f"fitting: median {_err_pct(ho_old):.0f}% → {_err_pct(ho_new):.0f}%, 90th percentile "
          f"{p90(ho_old):.0f}% → {p90(ho_new):.0f}%. Most downloads are on clean links, where both models are "
          "close, so the per-condition rows matter more than these totals.", ""]

    # Loss on a long path (0.3.1)
    geo = long_loss_segments()
    mathis = {tp: replace(f, loss_rtt_exp=1.0) for tp, f in cal.items()}
    L += ["## Loss on a long path (simulator 0.3.1)", "",
          f"GEO satellite (600 ms) with 1% loss, Cubic over TCP: sessions from {', '.join(LONG_LOSS_FILES.values())}, "
          "measured after 0.3.0. The exponent of 1 / RTT in the loss cap (`loss_rtt_exp`) is fitted on half of them "
          "(the fit half, by the same hash); the other half tests it. 0.3.0 is the same model with the exponent 1 "
          "(Mathis's 1 / RTT).", "",
          "| Half | Segment | n | Error 0.3.0 | Error 0.3.1 | Ratio 0.3.0 | Ratio 0.3.1 |", "|---|---|---|---|---|---|---|"]
    for half in (0, 1):
        for first in (True, False):
            g = [x for x in geo if x.half == half and x.transport == "tcp-cubic" and x.fresh == first]
            if not g:
                continue
            eo, en = log_err(g, mathis), log_err(g, cal)
            L.append(f"| {'fit' if half == 0 else 'test'} | {'first' if first else 'later'} | {len(g)} | "
                     f"{_err_pct(eo):.0f}% | {_err_pct(en):.0f}% | {_ratio(eo):.2f} | {_ratio(en):.2f} |")
    L += ["", "Cubic grows its window with elapsed time rather than per round trip, so its rate under loss falls "
          "more slowly than 1 / RTT; the fitted exponent is close to the square root. Single downloads still vary by "
          "about 40%: at 600 ms a few losses decide each one.", ""]

    # Sessions
    rows = _session_rows(1)
    L += ["## Held-out half: whole sessions", "",
          "Each held-out session that the simulator can replay (every algorithm except the full Fugu, which needs "
          "real TCP statistics) is simulated with each model on the same network, video and seed. "
          "Mean absolute difference from the real session:", "",
          "| Network | n | QoE 0.2.0 | QoE calibrated | Bitrate kbps 0.2.0 | Bitrate calibrated "
          "| Stall s 0.2.0 | Stall calibrated |", "|---|---|---|---|---|---|---|---|"]
    sims = []
    for r in rows:
        with transport.use_model("legacy"):
            old = simulate(r)
        new = simulate(r)
        sims.append((r, old, new))
    def mae(xs, k, which):
        return st.mean(abs(x[which][k] - x[0][k]) for x in xs)
    by_net: dict[str, list] = {}
    for x in sims:
        by_net.setdefault(x[0]["network"], []).append(x)
    for n in sorted(by_net):
        xs = by_net[n]
        L.append(f"| {n} | {len(xs)} | {mae(xs, 'qoe', 1):.2f} | {mae(xs, 'qoe', 2):.2f} | "
                 f"{mae(xs, 'avg_bitrate_kbps', 1):.0f} | {mae(xs, 'avg_bitrate_kbps', 2):.0f} | "
                 f"{mae(xs, 'rebuffer_time_s', 1):.2f} | {mae(xs, 'rebuffer_time_s', 2):.2f} |")
    L.append(f"| **all** | {len(sims)} | **{mae(sims, 'qoe', 1):.2f}** | **{mae(sims, 'qoe', 2):.2f}** | "
             f"**{mae(sims, 'avg_bitrate_kbps', 1):.0f}** | **{mae(sims, 'avg_bitrate_kbps', 2):.0f}** | "
             f"**{mae(sims, 'rebuffer_time_s', 1):.2f}** | **{mae(sims, 'rebuffer_time_s', 2):.2f}** |")
    noise = _repeat_noise()
    L += ["", "### How close two real runs of the same case are", "",
          f"{noise['cases']} cases (same protocol, network, algorithm and seed) were run more than once on the testbed. "
          "The mean absolute difference between two such runs is the floor for any simulator's session error:", "",
          "| Network | Pairs | QoE | Bitrate kbps | Stall s |", "|---|---|---|---|---|"]
    for n, v in noise["rows"]:
        L.append(f"| {n} | {v['n']} | {v['qoe']:.2f} | {v['avg_bitrate_kbps']:.0f} | {v['rebuffer_time_s']:.2f} |")

    # BBR gains (all paired sessions: the gain is a property of the pair, both halves)
    pairs = _bbr_pairs()
    L += ["", "## BBR's gain per network (all 88 Cubic/BBR pairs)", "",
          "QoE with the server on BBR minus QoE on Cubic, same network, algorithm and seed.", "",
          "| Network | Real | Simulator 0.2.0 | Calibrated |", "|---|---|---|---|"]
    for n in sorted({p[0]["network"] for p in pairs}):
        ps = [p for p in pairs if p[0]["network"] == n]
        L.append(f"| {n} | {st.mean(p[1]['qoe'] - p[0]['qoe'] for p in ps):+.2f} | "
                 f"{st.mean(p[3]['qoe'] - p[2]['qoe'] for p in ps):+.2f} | "
                 f"{st.mean(p[5]['qoe'] - p[4]['qoe'] for p in ps):+.2f} |")
    L.append(f"| **all** | **{st.mean(p[1]['qoe'] - p[0]['qoe'] for p in pairs):+.2f}** | "
             f"**{st.mean(p[3]['qoe'] - p[2]['qoe'] for p in pairs):+.2f}** | "
             f"**{st.mean(p[5]['qoe'] - p[4]['qoe'] for p in pairs):+.2f}** |")
    L += ["", "## Limits", "",
          "- Measured on one testbed: Linux 6.x TCP (Cubic, BBR v1) and aioquic 1.10 for HTTP/3, through netem and "
          "tbf. Production QUIC stacks differ from aioquic, notably in how they tolerate reordering.",
          "- Links up to about 7 Mbps, RTT 80, 200 and 600 ms, loss up to 3% (15% in bursts). The loss response was "
          "fitted at 80 ms; its RTT exponent at 600 ms (GEO with 1% loss, 0.3.1); Cubic's window ceiling at 600 ms. "
          "Loss at other RTTs (200-250 ms) is interpolated by the exponent, not measured.",
          "- netem reorders by sending a packet without its delay, so a reordered packet arrives a full RTT early. "
          "That is harsher than most reordering on real paths.",
          "- The 15 s outage has a single real download overlapping it.",
          "- tbf refills its 20 kB token bucket each time the emulator changes its rate, so on traces that change "
          "every 0.5 s (ramp_down, real_4g) real downloads get slightly more than the trace: 5-8% here. That is a "
          "testbed artifact; the simulator does not copy it.",
          "- Real runs of the same case differ (previous section), so a session-level error near that floor is as "
          "close as any deterministic simulator can get."]
    OUT_MD.write_text("\n".join(L) + "\n")
    chart(rows_for_chart, sims, OUT_PNG)
    return f"{OUT_MD}\n{OUT_PNG}"


def _repeat_noise() -> dict:
    import itertools
    groups: dict[tuple, list] = {}
    for rel in FILES.values():
        for line in (ROOT / rel).read_text().splitlines():
            r = json.loads(line)
            if "error" in r or r["algorithm"] == "fugu":
                continue
            groups.setdefault((r["protocol"], r["network"], r["algorithm"], r["seed"]), []).append(r)
    reps = {k: v for k, v in groups.items() if len(v) > 1}
    metrics = ("qoe", "avg_bitrate_kbps", "rebuffer_time_s")
    diffs: dict[str, list] = {}
    for k, v in reps.items():
        for a, b in itertools.combinations(v, 2):
            for net in (k[1], "**all**"):
                diffs.setdefault(net, []).append({m: abs(a[m] - b[m]) for m in metrics})
    rows = []
    for net in sorted(diffs, key=lambda n: (n == "**all**", n)):
        d = diffs[net]
        rows.append((net, {"n": len(d), **{m: st.mean(x[m] for x in d) for m in metrics}}))
    return {"cases": len(reps), "rows": rows}


def _q(xs, p):
    v = sorted(abs(x) for x in xs)
    return v[int(p * (len(v) - 1))]


def _bbr_pairs():
    from abrbench.packet.compare import simulate
    from abrbench.sim import transport
    rows = [json.loads(l) for l in (ROOT / FILES["bbr"]).read_text().splitlines()]
    rows = [r for r in rows if "error" not in r]
    cubic = {(r["network"], r["algorithm"], r["seed"]): r for r in rows if r["protocol"] == "http/1.1"}
    out = []
    for r in rows:
        if r["protocol"] != "http/1.1-bbr":
            continue
        c = cubic.get((r["network"], r["algorithm"], r["seed"]))
        if c is None:
            continue
        with transport.use_model("legacy"):
            oc, ob = simulate(c), simulate(r)
        out.append((c, r, oc, ob, simulate(c), simulate(r)))
    return out


def chart(rows, sims, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from abrbench.report import AXIS, GRID, INK, INK_2, SERIES

    rows = sorted(rows, key=lambda r: -r[1])
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, max(5.5, 0.26 * len(rows) + 1.5)),
                                 gridspec_kw={"width_ratios": [1.35, 1]})
    ys = range(len(rows))
    a1.barh([y - 0.2 for y in ys], [r[1] for r in rows], height=0.38, color=SERIES[1], label="simulator 0.2.0",
            zorder=2)
    a1.barh([y + 0.2 for y in ys], [r[2] for r in rows], height=0.38, color=SERIES[0], label="calibrated", zorder=2)
    a1.set_yticks(list(ys), [r[0] for r in rows], fontsize=8)
    a1.invert_yaxis()
    a1.set_xscale("log")
    a1.set_xlabel("Median download-time error, held-out half (%, log scale)", color=INK_2)
    a1.set_title("Each real download vs the simulator's prediction", loc="left", color=INK, fontsize=11)
    a1.legend(frameon=False, fontsize=9, loc="lower right")

    lo = min(min(x[0]["qoe"], x[1]["qoe"], x[2]["qoe"]) for x in sims)
    hi = max(max(x[0]["qoe"], x[1]["qoe"], x[2]["qoe"]) for x in sims)
    a2.plot([lo, hi], [lo, hi], color=AXIS, lw=1, zorder=1)
    a2.scatter([x[1]["qoe"] for x in sims], [x[0]["qoe"] for x in sims], s=22, color=SERIES[1],
               label="simulator 0.2.0", edgecolor="white", linewidth=0.8, zorder=2)
    a2.scatter([x[2]["qoe"] for x in sims], [x[0]["qoe"] for x in sims], s=22, color=SERIES[0],
               label="calibrated", edgecolor="white", linewidth=0.8, zorder=3)
    a2.set_xlabel("QoE, simulator", color=INK_2)
    a2.set_ylabel("QoE, real session", color=INK_2)
    a2.set_title("Held-out sessions", loc="left", color=INK, fontsize=11)
    a2.legend(frameon=False, fontsize=9)
    for ax in (a1, a2):
        ax.grid(color=GRID, lw=0.8, zorder=0)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color(AXIS)
        ax.tick_params(colors=INK_2, labelsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "fit":
        segs = load_segments()
        fits, log = fit_all(segs)
        out = {"fits": {tp: {k: v for k, v in asdict(f).items() if k != "name"} | {"name": tp}
                        for tp, f in fits.items()}, "log": log}
        OUT_JSON.write_text(json.dumps(out, indent=1) + "\n")
        for tp, f in fits.items():
            print(tp, f)
        print(OUT_JSON)
    else:
        print(build_report())


if __name__ == "__main__":
    main()
