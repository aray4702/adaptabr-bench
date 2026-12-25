"""Real-world check: the real dash.js player vs the simulator's dash.js model.

Plays a public DASH-IF test stream (Big Buck Bunny, 4 s segments, hosted on
Akamai) with the latest dash.js build in headless Google Chrome, over the
real internet. Chrome's network throttling (DevTools protocol) replays a
bench bandwidth trace every 0.5 s on top of the real path. The simulator then
runs `dashjs-dynamic` on the same trace with the stream's real segment sizes
(video + audio, read with HEAD requests) and the dash.js buffer target.

    .venv/bin/python -m abrbench.realworld [--traces markov step_drop oscillation] [--repeats 2]

Needs Playwright (`pip install playwright`) and an installed Google Chrome;
uses a fresh temporary browser profile. Writes results/realworld_raw.json,
results/realworld_dashjs.md and results/realworld_dashjs.png.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics as st
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MPD = "https://dash.akamaized.net/akamai/bbb_30fps/bbb_30fps.mpd"
DASHJS = "https://cdn.dashjs.org/latest/modern/umd/dash.all.min.js"
SEGMENTS = 30  # play the first 120 s
RTT_MS = 80  # the simulator's default RTT, added by Chrome per request
STABLE_BUFFER_S = 12.0  # dash.js streaming.buffer.stableBufferTime (default)
STALL_PENALTY = 4.3

PAGE = """<!doctype html><html><body><video id="v" muted playsinline></video>
<script src="%s"></script>
<script>
window.benchLog = {frags: [], waiting: [], playing: [], t0: null, version: dashjs.Version || ''};
const v = document.getElementById('v');
const p = dashjs.MediaPlayer().create();
p.updateSettings({debug: {logLevel: 0}});
p.on(dashjs.MediaPlayer.events.FRAGMENT_LOADING_COMPLETED, e => {
  const r = e.request;
  if (r.mediaType !== 'video' || r.type !== 'MediaSegment') return;
  const rep = r.representation || {};
  benchLog.frags.push({index: r.index, bw: rep.bandwidth || r.bandwidth || null, id: rep.id || null,
    url: r.url, bytes: r.bytesLoaded, start: r.requestStartDate ? +r.requestStartDate : null,
    first: r.firstByteDate ? +r.firstByteDate : null, end: r.requestEndDate ? +r.requestEndDate : null,
    now: Date.now()});
});
v.addEventListener('waiting', () => benchLog.waiting.push({t: Date.now(), pos: v.currentTime}));
v.addEventListener('playing', () => benchLog.playing.push({t: Date.now(), pos: v.currentTime}));
window.benchStart = () => { benchLog.t0 = Date.now(); p.initialize(v, "%s", true); };
window.benchPos = () => v.currentTime;
window.benchVersion = () => (p.getVersion ? p.getVersion() : '');
</script></body></html>"""


def manifest() -> dict:
    text = urllib.request.urlopen(MPD, timeout=30).read().decode()
    sets = re.findall(r"<AdaptationSet[^>]*contentType=\"(\w+)\".*?</AdaptationSet>", text, re.S)
    blocks = re.findall(r"(<AdaptationSet[^>]*contentType=\"\w+\".*?</AdaptationSet>)", text, re.S)
    out = {}
    for kind, block in zip(sets, blocks):
        tmpl = re.search(r'<SegmentTemplate duration="(\d+)" timescale="(\d+)" media="([^"]+)"', block)
        reps = [(rid, int(bw)) for rid, bw in re.findall(r'<Representation id="([^"]+)"[^>]*bandwidth="(\d+)"', block)]
        out[kind] = {"duration_s": int(tmpl.group(1)) / int(tmpl.group(2)), "media": tmpl.group(3),
                     "reps": sorted(reps, key=lambda x: x[1])}
    return out


def segment_sizes(man: dict) -> dict:
    """Content-Length of the first SEGMENTS segments of every representation."""
    base = MPD.rsplit("/", 1)[0] + "/"
    urls = []
    for kind in ("video", "audio"):
        m = man[kind]
        for rid, _ in m["reps"]:
            for n in range(1, SEGMENTS + 1):
                urls.append((kind, rid, n, base + m["media"].replace("$RepresentationID$", rid).replace("$Number$", str(n))))

    def head(u):
        req = urllib.request.Request(u[3], method="HEAD")
        return u[:3], int(urllib.request.urlopen(req, timeout=30).headers["Content-Length"])

    with ThreadPoolExecutor(8) as pool:
        return {f"{k}|{r}|{n}": size for (k, r, n), size in pool.map(head, urls)}


def bench_trace(name: str, seed: int):
    from abrbench.scenarios import NETWORKS
    return NETWORKS[name].build(seed).trace


def play(trace, seed_label: str) -> dict:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True,
                                     args=["--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context()
        page = ctx.new_page()
        page.route("http://bench.local/page.html",
                   lambda route: route.fulfill(content_type="text/html", body=PAGE % (DASHJS, MPD)))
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
        limit = SEGMENTS * 4.0 + 240
        while time.time() - t0 < limit:
            t = time.time() - t0
            throttle(trace.piece_at(t)[0])
            if page.evaluate("benchPos()") >= SEGMENTS * 4.0 - 0.5:
                break
            time.sleep(0.5)
        log = page.evaluate("benchLog")
        log["dashjs_version"] = page.evaluate("benchVersion()")
        log["wall_t0_ms"] = t0 * 1000
        log["timed_out"] = time.time() - t0 >= limit
        browser.close()
    log["trace"] = seed_label
    return log


def real_metrics(log: dict, ladder: list[int]) -> dict:
    t0 = log["t0"]
    frags = {}
    for f in log["frags"]:
        frags[f["index"]] = f  # last download of each index wins (replacements)
    idxs = sorted(i for i in frags if i is not None)[:SEGMENTS]
    bws = [frags[i]["bw"] for i in idxs]
    first_play = log["playing"][0]["t"] if log["playing"] else None
    startup = (first_play - t0) / 1000 if first_play else float("nan")
    stall = 0.0
    if first_play:
        ws = [w for w in log["waiting"] if w["t"] > first_play and w["pos"] < SEGMENTS * 4.0 - 1]
        for w in ws:
            nxt = [p["t"] for p in log["playing"] if p["t"] > w["t"]]
            if nxt:
                stall += (nxt[0] - w["t"]) / 1000
    return summarize(bws, stall, startup, ladder) | {
        "qualities": [ladder.index(b) if b in ladder else None for b in bws],
        "first_byte_times": [(frags[i]["first"] - t0) / 1000 if frags[i]["first"] else None for i in idxs]}


def summarize(bws: list[int], stall: float, startup: float, ladder: list[int]) -> dict:
    mb = [b / 1e6 for b in bws]
    sw = sum(1 for a, b in zip(bws, bws[1:]) if a != b)
    smooth = sum(abs(a - b) for a, b in zip(mb, mb[1:]))
    n = max(1, len(mb))
    return {"segments": len(bws), "avg_bitrate_kbps": sum(bws) / n / 1000, "switches": sw, "stall_s": stall,
            "startup_s": startup,
            "qoe": (sum(mb) - STALL_PENALTY * stall - STALL_PENALTY * startup - smooth) / n}


def simulate(trace, man: dict, sizes: dict) -> dict:
    from abrbench.algorithms import BBA, DashDynamic, GuardedAlgorithm
    from abrbench.sim.network import NetworkModel
    from abrbench.sim.player import default_config, run_session, vod_content
    from abrbench.sim.video import VideoManifest
    from abrbench.types import PlaybackMode

    vreps = man["video"]["reps"]
    arid = man["audio"]["reps"][0][0]
    seg = [tuple(sizes[f"video|{rid}|{n}"] + sizes[f"audio|{arid}|{n}"] for rid, _ in vreps)
           for n in range(1, SEGMENTS + 1)]
    video = VideoManifest("bbb_30fps", tuple(bw for _, bw in vreps), man["video"]["duration_s"], tuple(seg))
    cfg = default_config(PlaybackMode.VOD, video.segment_duration_s, max_buffer_s=STABLE_BUFFER_S)
    algo = GuardedAlgorithm(DashDynamic(), BBA())
    log = run_session(algo, vod_content(video), NetworkModel(trace, rtt_s=RTT_MS / 1000), config=cfg)
    ladder = [bw for _, bw in vreps]
    done = [s for s in log.segments if not s.aborted]  # abandoned requests are re-requested
    bws = [s.bitrate_bps for s in done]
    stall = sum(d for _, d in log.stalls)
    return summarize(bws, stall, log.startup_delay_s, ladder) | {
        "abandonments": log.abandonments,
        "qualities": [s.quality for s in done],
        "first_byte_times": [s.request_time_s + s.ttfb_s for s in done]}


def report(raw: dict) -> str:
    ladder = raw["ladder"]
    L = ["# Real-world check: dash.js in Chrome vs the simulator", "",
         f"Real dash.js {raw.get('dashjs_version') or '(latest)'} ({DASHJS}) with default settings plays the first",
         f"{SEGMENTS} segments (120 s) of the DASH-IF test stream {MPD} in headless Google Chrome over the real",
         f"internet. Chrome's DevTools network throttling replays a bench bandwidth trace every 0.5 s and adds",
         f"{RTT_MS} ms per request. The simulator runs `dashjs-dynamic@3` on the same trace with the stream's real",
         f"segment sizes (video + audio), {RTT_MS} ms RTT and a {STABLE_BUFFER_S:.0f} s buffer target (dash.js",
         "stableBufferTime). Ladder: " + ", ".join(f"{b / 1000:.0f}" for b in ladder) + " kbps.",
         f"Unthrottled download speed measured before the runs: {raw['unthrottled_mbps']:.1f} Mbps.", "",
         "| Trace | Run | Bitrate kbps real / sim | Switches real / sim | Stall s real / sim | Startup s real / sim "
         "| QoE real / sim | Same quality |", "|---|---|---|---|---|---|---|---|"]
    for r in raw["runs"]:
        a, b = r["real"], r["sim"]
        n = min(len(a["qualities"]), len(b["qualities"]))
        same = sum(1 for x, y in zip(a["qualities"][:n], b["qualities"][:n]) if x == y) / max(1, n)
        within1 = sum(1 for x, y in zip(a["qualities"][:n], b["qualities"][:n])
                      if x is not None and abs(x - y) <= 1) / max(1, n)
        r["same"], r["within1"] = same, within1
        L.append(f"| {r['trace']} | {r['repeat']} | {a['avg_bitrate_kbps']:.0f} / {b['avg_bitrate_kbps']:.0f} | "
                 f"{a['switches']} / {b['switches']} | {a['stall_s']:.2f} / {b['stall_s']:.2f} | "
                 f"{a['startup_s']:.2f} / {b['startup_s']:.2f} | {a['qoe']:.2f} / {b['qoe']:.2f} | "
                 f"{same:.0%} exact, {within1:.0%} within one step |")
    md = ROOT / "results/realworld_dashjs.md"
    md.write_text("\n".join(L) + "\n")
    chart(raw, ROOT / "results/realworld_dashjs.png")
    return str(md)


def chart(raw: dict, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from abrbench.report import AXIS, GRID, INK, INK_2, SERIES

    runs = [r for r in raw["runs"] if r["repeat"] == 0]
    ladder = raw["ladder"]
    fig, axes = plt.subplots(len(runs), 1, figsize=(10, 2.6 * len(runs)), sharex=True, squeeze=False)
    for ax, r in zip(axes[:, 0], runs):
        tr = bench_trace(*r["trace_key"])
        ts = [i * 0.5 for i in range(int(200 / 0.5))]
        ax.plot(ts, [tr.piece_at(t)[0] / 1000 for t in ts], color=AXIS, lw=1.2, drawstyle="steps-post",
                label="trace bandwidth")
        for k, (who, color) in enumerate((("sim", SERIES[0]), ("real", SERIES[1]))):
            q = r[who]["qualities"]
            t = r[who]["first_byte_times"]
            pts = [(x, ladder[y] / 1000) for x, y in zip(t, q) if x is not None and y is not None]
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color, lw=2, drawstyle="steps-post",
                    label="simulator dash.js model" if who == "sim" else "real dash.js")
        ax.set_title(r["trace"], loc="left", color=INK, fontsize=10)
        ax.set_ylabel("kbps", color=INK_2)
        ax.set_ylim(0, 7000)
        ax.grid(color=GRID, lw=0.8)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=INK_2, labelsize=9)
    axes[0, 0].legend(frameon=False, fontsize=9, ncol=3, loc="upper right")
    axes[-1, 0].set_xlabel("Session time (s); each segment's bitrate starts when its first byte arrives", color=INK_2)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--traces", nargs="+", default=["markov", "step_drop", "oscillation"])
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--only-report", action="store_true")
    args = ap.parse_args()
    raw_path = ROOT / "results/realworld_raw.json"
    if args.only_report:  # recompute both sides from the stored browser logs
        raw = json.loads(raw_path.read_text())
        if "manifest" not in raw:  # fetched once (MPD and HEAD requests), then kept with the runs
            raw["manifest"] = manifest()
            raw["sizes"] = segment_sizes(raw["manifest"])
        man, sizes = raw["manifest"], raw["sizes"]
        for r in raw["runs"]:
            r["real"] = real_metrics(r["log"], raw["ladder"])
            r["sim"] = simulate(bench_trace(*r["trace_key"]), man, sizes)
        raw_path.write_text(json.dumps(raw))
        print(report(raw))
        return
    man = manifest()
    sizes = segment_sizes(man)
    ladder = [bw for _, bw in man["video"]["reps"]]
    top = man["video"]["reps"][-1][0]
    url = MPD.rsplit("/", 1)[0] + "/" + man["video"]["media"].replace("$RepresentationID$", top).replace("$Number$", "5")
    t = time.time()
    n = len(urllib.request.urlopen(url, timeout=60).read())
    unthrottled = n * 8 / (time.time() - t) / 1e6
    print(f"unthrottled download: {unthrottled:.1f} Mbps")
    raw = {"ladder": ladder, "unthrottled_mbps": unthrottled, "runs": []}
    for name in args.traces:
        trace = bench_trace(name, 0)
        sim = simulate(trace, man, sizes)
        for k in range(args.repeats):
            log = play(trace, name)
            raw["dashjs_version"] = log.get("dashjs_version")
            real = real_metrics(log, ladder)
            raw["runs"].append({"trace": name, "trace_key": [name, 0], "repeat": k, "real": real, "sim": sim,
                                "timed_out": log["timed_out"], "log": log})
            print(f"{name} #{k}: real qoe {real['qoe']:.2f} kbps {real['avg_bitrate_kbps']:.0f} stall "
                  f"{real['stall_s']:.2f} | sim qoe {sim['qoe']:.2f} kbps {sim['avg_bitrate_kbps']:.0f} "
                  f"stall {sim['stall_s']:.2f}", flush=True)
            raw_path.write_text(json.dumps(raw))
    print(report(raw))


if __name__ == "__main__":
    main()
