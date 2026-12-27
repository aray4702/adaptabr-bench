"""Real-world check of dash.js's low-latency rules: L2A and LoL+ in Chrome vs the simulator.

Plays the DASH-IF low-latency test stream (livesim2 `testpic4_8s`: three
video levels of 306, 607 and 1,203 kbps, 8 s segments sent with chunked
transfer in 1 s chunks, target latency 3.5 s from the stream's
ServiceDescription) with dash.js 5.3.0 in headless Google Chrome, over the
real internet. Each run turns on one rule alone, as dash.js documents them
("tested as standalone rules"): L2A with dash.js's default catch-up, or LoL+
with its own catch-up mode; the playback rate may move 10% either way (the
bench's bound). Chrome's network throttling replays a bench bandwidth trace,
scaled by 0.4 so the ladder's choices matter, every 0.5 s, and adds 80 ms per
request.

The simulator then runs `dashjs-l2a` or `dashjs-lolp` in low-latency live on
the same scaled trace, with the stream's ladder, segment and chunk duration,
target latency and measured segment sizes (video + audio).

    .venv/bin/python -m abrbench.realworld_ll [--traces markov step_drop oscillation] [--seconds 180]

Needs Playwright (`pip install playwright`) and an installed Google Chrome.
Writes results/realworld_ll_raw.json and results/realworld_ll.md.
"""

from __future__ import annotations

import argparse
import json
import statistics as st
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://livesim2.dashif.org/livesim2/chunkdur_1/ato_7/testpic4_8s/"
MPD = BASE + "Manifest.mpd"
DASHJS = "https://cdn.dashjs.org/v5.3.0/modern/umd/dash.all.min.js"
LADDER = [("V300", 306320), ("V600", 607498), ("V1200", 1203197)]
AUDIO = "A48"
SEG_S = 8.0
CHUNK_S = 1.0
TARGET_LATENCY_S = 3.5  # the stream's ServiceDescription (min 2.625, max 7)
MAX_LATENCY_S = 20.0  # where the model jumps to the live edge (see simulate)
RTT_MS = 80
TRACE_SCALE = 0.4
RATE_BOUND = 0.1

RULE_SETTINGS = {
    "l2a": {"rule": "l2ARule", "catchup": "liveCatchupModeDefault"},
    "lolp": {"rule": "loLPRule", "catchup": "liveCatchupModeLoLP"},
}

PAGE = """<!doctype html><html><body><video id="v" muted playsinline></video>
<script src="%(dashjs)s"></script>
<script>
const RULE = %(rule)s, MODE = %(mode)s;
window.benchLog = {frags: [], waiting: [], playing: [], samples: [], t0: null};
const v = document.getElementById('v');
const p = dashjs.MediaPlayer().create();
const rules = {throughputRule: {active: false}, bolaRule: {active: false}, insufficientBufferRule: {active: false},
  switchHistoryRule: {active: false}, droppedFramesRule: {active: false}, abandonRequestsRule: {active: false},
  l2ARule: {active: RULE === 'l2ARule'}, loLPRule: {active: RULE === 'loLPRule'}};
p.updateSettings({debug: {logLevel: 0}, streaming: {abr: {rules: rules},
  liveCatchup: {enabled: true, mode: MODE, playbackRate: {min: -%(bound)s, max: %(bound)s}}}});
p.on(dashjs.MediaPlayer.events.FRAGMENT_LOADING_COMPLETED, e => {
  const r = e.request;
  if (r.mediaType !== 'video' || r.type !== 'MediaSegment') return;
  const rep = r.representation || {};
  benchLog.frags.push({index: r.index, bw: rep.bandwidth || r.bandwidth || null, url: r.url, bytes: r.bytesLoaded,
    start: r.requestStartDate ? +r.requestStartDate : null, first: r.firstByteDate ? +r.firstByteDate : null,
    end: r.requestEndDate ? +r.requestEndDate : null, now: Date.now()});
});
v.addEventListener('waiting', () => benchLog.waiting.push({t: Date.now(), pos: v.currentTime}));
v.addEventListener('playing', () => benchLog.playing.push({t: Date.now(), pos: v.currentTime}));
window.benchStart = () => { benchLog.t0 = Date.now(); p.initialize(v, %(mpd)s, true); };
window.benchSample = () => {
  let lat = null, buf = null;
  try { lat = p.getCurrentLiveLatency(); } catch (e) {}
  try { buf = p.getDashMetrics().getCurrentBufferLevel('video'); } catch (e) {}
  benchLog.samples.push({t: Date.now(), latency: lat, rate: v.playbackRate, buffer: buf, paused: v.paused});
};
window.benchVersion = () => (p.getVersion ? p.getVersion() : '');
</script></body></html>"""


def segment_sizes(n_segments: int = 3) -> dict[str, float]:
    """Mean size of the last few complete segments of each representation (bytes)."""
    now = int(time.time() // SEG_S)
    urls = [(rid, BASE + f"{rid}/{k}.m4s") for rid, _ in LADDER + [(AUDIO, 0)]
            for k in range(now - 2 - n_segments, now - 2)]

    def get(u):
        with urllib.request.urlopen(u[1], timeout=60) as r:
            return u[0], len(r.read())

    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(get, urls))
    return {rid: st.fmean(s for r, s in got if r == rid) for rid, _ in LADDER + [(AUDIO, 0)]}


def bench_trace(name: str, seed: int = 0):
    from abrbench.scenarios import NETWORKS
    from abrbench.sim.network import BandwidthTrace
    tr = NETWORKS[name].build(seed).trace
    return BandwidthTrace(name=f"{name}x{TRACE_SCALE}", times_s=tr.times_s, duration_s=tr.duration_s,
                          bandwidth_bps=tuple(b * TRACE_SCALE for b in tr.bandwidth_bps))


def play(rule: str, trace, seconds: float) -> dict:
    from playwright.sync_api import sync_playwright

    cfg = RULE_SETTINGS[rule]
    page_html = PAGE % {"dashjs": DASHJS, "rule": json.dumps(cfg["rule"]), "mode": json.dumps(cfg["catchup"]),
                        "bound": RATE_BOUND, "mpd": json.dumps(MPD)}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True,
                                     args=["--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context()
        page = ctx.new_page()
        page.route("http://bench.local/page.html",
                   lambda route: route.fulfill(content_type="text/html", body=page_html))
        page.goto("http://bench.local/page.html")
        page.wait_for_function("typeof dashjs !== 'undefined'", timeout=60000)
        cdp = ctx.new_cdp_session(page)
        cdp.send("Network.enable")

        def throttle(bps: float) -> None:
            cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": RTT_MS,
                                                          "downloadThroughput": max(bps, 8000) / 8,
                                                          "uploadThroughput": 2e6})
        throttle(trace.piece_at(0.0)[0])
        t0 = time.time()
        page.evaluate("benchStart()")
        while time.time() - t0 < seconds:
            throttle(trace.piece_at(time.time() - t0)[0])
            page.evaluate("benchSample()")
            time.sleep(0.5)
        log = page.evaluate("benchLog")
        log["dashjs_version"] = page.evaluate("benchVersion()")
        browser.close()
    log["rule"], log["trace"], log["seconds"] = rule, trace.name, seconds
    return log


def real_metrics(log: dict) -> dict:
    t0 = log["t0"]
    ladder = [bw for _, bw in LADDER]
    # Video fragments in download order. dash.js 5.3.0 leaves the request's
    # start and end dates empty in FRAGMENT_LOADING_COMPLETED, so the order is
    # by first byte (or by the time the event fired).
    frags = sorted((f for f in log["frags"] if "/V" in (f.get("url") or "") and f.get("bw")),
                   key=lambda f: f.get("first") or f.get("now"))
    qs = [min(range(len(ladder)), key=lambda i: abs(ladder[i] - (f["bw"] or 0))) for f in frags]
    first_play = log["playing"][0]["t"] if log["playing"] else None
    stall = 0.0
    if first_play:
        for w in log["waiting"]:
            if w["t"] <= first_play:
                continue
            nxt = [p["t"] for p in log["playing"] if p["t"] > w["t"]]
            stall += ((nxt[0] if nxt else t0 + log["seconds"] * 1000) - w["t"]) / 1000
    samples = [s for s in log["samples"] if first_play and s["t"] > first_play and s["latency"]]
    return {"qualities": qs, "avg_bitrate_kbps": st.fmean(ladder[q] for q in qs) / 1000 if qs else float("nan"),
            "switches": sum(1 for a, b in zip(qs, qs[1:]) if a != b), "stall_s": stall,
            "startup_s": (first_play - t0) / 1000 if first_play else float("nan"),
            "latency_s": st.fmean(s["latency"] for s in samples) if samples else float("nan"),
            "rate_dev": st.fmean(abs(s["rate"] - 1) for s in samples) if samples else float("nan")}


def simulate(rule: str, trace, sizes: dict, seconds: float) -> dict:
    from abrbench.algorithms import BBA, GuardedAlgorithm
    from abrbench.algorithms.lowlatency import L2A, LoLP
    from abrbench.sim.metrics import compute_metrics
    from abrbench.sim.network import NetworkModel
    from abrbench.sim.player import Content, default_config, run_session
    from abrbench.sim.video import VideoManifest
    from abrbench.types import PlaybackMode

    n = int((120 + seconds) / SEG_S) + 40
    per_seg = tuple(sizes[rid] + sizes[AUDIO] for rid, _ in LADDER)
    video = VideoManifest("testpic4_8s", tuple(bw for _, bw in LADDER), SEG_S, tuple(per_seg for _ in range(n)))
    content = Content(PlaybackMode.LL_LIVE, (video,), chunks_per_segment=int(SEG_S / CHUNK_S), encoder_delay_s=0.0,
                      name="testpic4_8s")
    # Segments are longer than the bench's 8 s low-latency buffer cap: the cap is
    # raised so the live edge, not the cap, limits the buffer (as in dash.js).
    # dash.js's liveCatchup.maxDrift is unset by default, but in the recorded
    # sessions it still jumped forward after long stalls: latency peaked at
    # about 22 s and fell back near the target. The model jumps past MAX_LATENCY_S.
    cfg = default_config(PlaybackMode.LL_LIVE, SEG_S, target_latency_s=TARGET_LATENCY_S, max_latency_s=MAX_LATENCY_S,
                         max_buffer_s=30.0, session_s=seconds)
    algo = GuardedAlgorithm(L2A() if rule == "l2a" else LoLP(), BBA(), budget_s=1.0)
    log = run_session(algo, content, NetworkModel(trace, rtt_s=RTT_MS / 1000), config=cfg, seed=0)
    m = compute_metrics(log)
    qs = [s.quality for s in log.segments if not s.aborted]
    ladder = [bw for _, bw in LADDER]
    return {"qualities": qs, "avg_bitrate_kbps": st.fmean(ladder[q] for q in qs) / 1000 if qs else float("nan"),
            "switches": sum(1 for a, b in zip(qs, qs[1:]) if a != b), "stall_s": m.rebuffer_time_s,
            "startup_s": m.startup_delay_s, "latency_s": m.latency_mean_s,
            "rate_dev": m.rate_change_mean, "algorithm": algo.label}


def report(raw: dict) -> str:
    L = ["# Real-world check: dash.js L2A and LoL+ in Chrome vs the simulator", "",
         f"dash.js {raw.get('dashjs_version') or '5.3.0'} plays the DASH-IF low-latency test stream {MPD} "
         f"(levels {', '.join(f'{bw / 1000:.0f}' for _, bw in LADDER)} kbps; {SEG_S:.0f} s segments in "
         f"{CHUNK_S:.0f} s chunks; target latency {TARGET_LATENCY_S} s) in headless Google Chrome for "
         f"{raw['seconds']:.0f} s per run, with one ABR rule active and its catch-up mode, playback rate within "
         f"±{RATE_BOUND:.0%}. Chrome's throttling replays a bench trace scaled by {TRACE_SCALE} every 0.5 s and adds "
         f"{RTT_MS} ms per request. The simulator runs the bench's model of the same rule in low-latency live on the "
         "same trace with the stream's ladder and measured segment sizes "
         "(" + ", ".join(f"{rid} {raw['sizes'][rid] / 1e3:.0f} kB" for rid in raw["sizes"]) + ").", "",
         "| Rule | Trace | Bitrate kbps real / sim | Switches real / sim | Stall s real / sim | Latency s real / sim "
         "| Mean rate change real / sim | Same quality | Within one level |",
         "|---|---|---|---|---|---|---|---|---|"]
    for run in raw["runs"]:
        a, b = run["real"], run["sim"]
        k = min(len(a["qualities"]), len(b["qualities"]))
        same = sum(1 for x, y in zip(a["qualities"][:k], b["qualities"][:k]) if x == y) / max(1, k)
        within = sum(1 for x, y in zip(a["qualities"][:k], b["qualities"][:k]) if abs(x - y) <= 1) / max(1, k)
        run["same"], run["within1"] = same, within
        L.append(f"| {run['rule']} | {run['trace']} | {a['avg_bitrate_kbps']:.0f} / {b['avg_bitrate_kbps']:.0f} | "
                 f"{a['switches']} / {b['switches']} | {a['stall_s']:.1f} / {b['stall_s']:.1f} | "
                 f"{a['latency_s']:.2f} / {b['latency_s']:.2f} | {a['rate_dev']:.3f} / {b['rate_dev']:.3f} | "
                 f"{same:.0%} | {within:.0%} |")
    L += ["", "Qualities are compared segment by segment in download order over the segments both played. "
          "Latency is dash.js's getCurrentLiveLatency() sampled every 0.5 s after playback starts; the simulator's "
          "is its mean live latency. Unthrottled speed measured before the runs: "
          f"{raw['unthrottled_mbps']:.1f} Mbps."]
    return "\n".join(L) + "\n"


def unthrottled_mbps() -> float:
    now = int(time.time() // SEG_S) - 3
    t = time.time()
    with urllib.request.urlopen(BASE + f"V1200/{now}.m4s", timeout=60) as r:
        n = len(r.read())
    return n * 8 / (time.time() - t) / 1e6


def rebuild() -> None:
    """Recompute both sides and the report from the saved recordings, without Chrome."""
    raw = json.loads((ROOT / "results/realworld_ll_raw.json").read_text())
    for res in raw["runs"]:
        res["real"] = real_metrics(res["log"])
        res["sim"] = simulate(res["rule"], bench_trace(res["trace"]), raw["sizes"], raw["seconds"])
    md = report(raw)
    (ROOT / "results/realworld_ll_raw.json").write_text(json.dumps(raw) + "\n")
    (ROOT / "results/realworld_ll.md").write_text(md)
    print(md)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true", help="recompute from results/realworld_ll_raw.json")
    ap.add_argument("--traces", nargs="+", default=["markov", "step_drop", "oscillation"])
    ap.add_argument("--rules", nargs="+", default=["l2a", "lolp"])
    ap.add_argument("--seconds", type=float, default=180.0)
    ap.add_argument("--parallel", type=int, default=2)
    args = ap.parse_args()
    if args.rebuild:
        return rebuild()
    raw = {"seconds": args.seconds, "unthrottled_mbps": unthrottled_mbps(), "sizes": segment_sizes(), "runs": []}
    jobs = [(rule, name) for name in args.traces for rule in args.rules]

    def one(job):
        rule, name = job
        log = play(rule, bench_trace(name), args.seconds)
        return {"rule": rule, "trace": name, "log": log}

    with ThreadPoolExecutor(args.parallel) as pool:
        for res in pool.map(one, jobs):
            raw["dashjs_version"] = res["log"].get("dashjs_version")
            res["real"] = real_metrics(res["log"])
            res["sim"] = simulate(res["rule"], bench_trace(res["trace"]), raw["sizes"], args.seconds)
            raw["runs"].append(res)
            print(res["rule"], res["trace"], {k: v for k, v in res["real"].items() if k != "qualities"}, flush=True)
    md = report(raw)
    (ROOT / "results/realworld_ll_raw.json").write_text(json.dumps(raw) + "\n")
    (ROOT / "results/realworld_ll.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
