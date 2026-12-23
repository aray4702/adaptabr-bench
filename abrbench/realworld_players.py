"""Real-world check for Shaka Player and hls.js, as abrbench/realworld.py does
for dash.js: the real player in headless Google Chrome over the real
internet, with Chrome's DevTools throttling replaying a bench bandwidth trace
every 0.5 s (plus 80 ms per request), against the bench's model of the same
player on the same trace and the stream's real segment sizes.

* Shaka Player (latest 4.x/5.x build from jsDelivr), default settings, on the
  same DASH-IF Big Buck Bunny stream as the dash.js check (4 s segments,
  separate audio). Simulator: `shaka@2` with Shaka's 10 s buffering goal.
* hls.js (latest 1.x build from jsDelivr), default settings, on Mux's public
  hls.js test stream (test-streams.mux.dev/x36xhzz: 5 renditions,
  246-6222 kbps, 10 s MPEG-TS segments with muxed audio). Simulator: `hlsjs@2`
  with hls.js's 30 s maxBufferLength.

    .venv/bin/python -m abrbench.realworld_players [--players shaka hlsjs] [--repeats 1]

Writes results/realworld_<player>_raw.json, results/realworld_<player>.md and
results/realworld_<player>.png.
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from abrbench.realworld import MPD, RTT_MS, STALL_PENALTY, bench_trace, manifest, segment_sizes

ROOT = Path(__file__).resolve().parents[1]
SHAKA = "https://cdn.jsdelivr.net/npm/shaka-player@latest/dist/shaka-player.compiled.js"
HLSJS = "https://cdn.jsdelivr.net/npm/hls.js@1/dist/hls.min.js"
HLS_MASTER = "https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8"

COMMON_JS = """
window.benchLog = {frags: [], waiting: [], playing: [], t0: null};
const v = document.getElementById('v');
v.muted = true;
v.addEventListener('waiting', () => benchLog.waiting.push({t: Date.now(), pos: v.currentTime}));
v.addEventListener('playing', () => benchLog.playing.push({t: Date.now(), pos: v.currentTime}));
window.benchPos = () => v.currentTime;
const perfToEpoch = t => (t ? Date.now() - performance.now() + t : null);
"""

SHAKA_PAGE = """<!doctype html><html><body><video id="v" muted playsinline></video>
<script src="%(lib)s"></script><script>""" + COMMON_JS + """
shaka.polyfill.installAll();
const p = new shaka.Player();
window.benchVersion = () => shaka.Player.version;
p.getNetworkingEngine().registerResponseFilter((type, r) => {
  if (type !== shaka.net.NetworkingEngine.RequestType.SEGMENT) return;
  const now = Date.now();
  benchLog.frags.push({url: r.uri, bytes: r.data ? r.data.byteLength : null,
                       start: r.timeMs ? now - r.timeMs : null, now: now});
});
window.benchStart = async () => {
  benchLog.t0 = Date.now();
  await p.attach(v);
  await p.load("%(url)s");
  v.play();
};
</script></body></html>"""

HLSJS_PAGE = """<!doctype html><html><body><video id="v" muted playsinline></video>
<script src="%(lib)s"></script><script>""" + COMMON_JS + """
const h = new Hls();
window.benchVersion = () => Hls.version;
h.on(Hls.Events.FRAG_LOADED, (e, d) => {
  const f = d.frag, s = f.stats || d.stats || {};
  if (f.type && f.type !== 'main') return;
  const ld = s.loading || {};
  benchLog.frags.push({index: f.sn, bw: h.levels[f.level] ? h.levels[f.level].bitrate : null,
                       bytes: s.total || s.loaded || null, start: perfToEpoch(ld.start),
                       first: perfToEpoch(ld.first), now: Date.now()});
});
window.benchStart = () => {
  benchLog.t0 = Date.now();
  h.loadSource("%(url)s");
  h.attachMedia(v);
  h.on(Hls.Events.MANIFEST_PARSED, () => v.play());
};
</script></body></html>"""


# --------------------------------------------------------------------- streams

def dash_stream(segments: int) -> dict:
    man = manifest()
    sizes = segment_sizes(man)  # first 30 segments of every representation
    vreps = man["video"]["reps"]
    arid = man["audio"]["reps"][0][0]
    seg = [tuple(sizes[f"video|{rid}|{n}"] + sizes[f"audio|{arid}|{n}"] for rid, _ in vreps)
           for n in range(1, segments + 1)]
    ids = [rid for rid, _ in vreps]
    # media template "$RepresentationID$/$RepresentationID$_$Number$.m4v": the
    # folder is the representation, the trailing number the segment
    pat = re.compile(r"/([^/]+)/[^/]+_(\d+)\.m4v(?:\?.*)?$")
    return {"url": MPD, "ladder": [bw for _, bw in vreps], "duration_s": man["video"]["duration_s"],
            "sizes": seg, "ids": ids, "pattern": pat.pattern, "max_buffer_s": 10.0, "segments": segments}


def hls_stream(segments: int) -> dict:
    base = HLS_MASTER.rsplit("/", 1)[0] + "/"
    master = urllib.request.urlopen(HLS_MASTER, timeout=30).read().decode()
    variants = re.findall(r"BANDWIDTH=(\d+)[^\n]*\n([^\n#]+)", master)
    first_listed = int(variants[0][0])
    variants = sorted((int(bw), base + uri.strip()) for bw, uri in variants)
    seg_urls, dur = [], None
    for bw, uri in variants:
        text = urllib.request.urlopen(uri, timeout=30).read().decode()
        durs = [float(x) for x in re.findall(r"#EXTINF:([\d.]+)", text)]
        dur = dur or durs[0]
        ub = uri.rsplit("/", 1)[0] + "/"
        segs = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
        seg_urls.append([s if s.startswith("http") else ub + s for s in segs[:segments]])

    def head(u):
        req = urllib.request.Request(u, method="HEAD")
        return int(urllib.request.urlopen(req, timeout=30).headers["Content-Length"])

    with ThreadPoolExecutor(8) as pool:
        flat = list(pool.map(head, [u for row in seg_urls for u in row]))
    per_q = [flat[i * segments:(i + 1) * segments] for i in range(len(variants))]
    seg = [tuple(per_q[q][n] for q in range(len(variants))) for n in range(segments)]
    return {"url": HLS_MASTER, "ladder": [bw for bw, _ in variants], "duration_s": dur, "sizes": seg,
            "max_buffer_s": 30.0, "segments": segments, "first_listed_bps": first_listed}


PLAYERS = {
    "shaka": {"label": "Shaka Player", "lib": SHAKA, "page": SHAKA_PAGE, "stream": lambda: dash_stream(30),
              "lib_ready": "typeof shaka !== 'undefined'", "model": "shaka@2",
              "buffer_rule": "10 s bufferingGoal"},
    "hlsjs": {"label": "hls.js", "lib": HLSJS, "page": HLSJS_PAGE, "stream": lambda: hls_stream(12),
              "lib_ready": "typeof Hls !== 'undefined'", "model": "hlsjs@2",
              "buffer_rule": "max(60 MB ÷ level bitrate, 30 s), at most 600 s"},
}


# ------------------------------------------------------------------- playback

def play(player: str, stream: dict, trace) -> dict:
    from playwright.sync_api import sync_playwright

    cfg = PLAYERS[player]
    page_html = cfg["page"] % {"lib": cfg["lib"], "url": stream["url"]}
    end_pos = stream["segments"] * stream["duration_s"] - 0.5
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True,
                                     args=["--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context()
        page = ctx.new_page()
        page.route("http://bench.local/page.html",
                   lambda route: route.fulfill(content_type="text/html", body=page_html))
        page.goto("http://bench.local/page.html")
        page.wait_for_function(cfg["lib_ready"], timeout=60000)
        cdp = ctx.new_cdp_session(page)
        cdp.send("Network.enable")

        def throttle(bps: float) -> None:
            cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": RTT_MS,
                                                          "downloadThroughput": max(bps, 8000) / 8,
                                                          "uploadThroughput": 2e6})
        throttle(trace.piece_at(0.0)[0])
        t0 = time.time()
        page.evaluate("benchStart()")
        limit = end_pos + 240
        while time.time() - t0 < limit:
            throttle(trace.piece_at(time.time() - t0)[0])
            if page.evaluate("benchPos()") >= end_pos:
                break
            time.sleep(0.5)
        log = page.evaluate("benchLog")
        log["version"] = page.evaluate("benchVersion()")
        log["timed_out"] = time.time() - t0 >= limit
        browser.close()
    return log


def _summary(bws, stall, startup):
    mb = [b / 1e6 for b in bws]
    n = max(1, len(mb))
    return {"segments": len(bws), "avg_bitrate_kbps": sum(bws) / n / 1000,
            "switches": sum(1 for a, b in zip(bws, bws[1:]) if a != b), "stall_s": stall, "startup_s": startup,
            "qoe": (sum(mb) - STALL_PENALTY * stall - STALL_PENALTY * startup
                    - sum(abs(a - b) for a, b in zip(mb, mb[1:]))) / n}


def real_metrics(log: dict, stream: dict) -> dict:
    ladder, n_seg, dur = stream["ladder"], stream["segments"], stream["duration_s"]
    frags = {}
    for f in log["frags"]:
        if "pattern" in stream:  # DASH via Shaka: representation and number from the URL
            m = re.search(stream["pattern"], f["url"] or "")
            if not m or m.group(1) not in stream["ids"]:
                continue  # audio or init segment
            f = dict(f, index=int(m.group(2)) - 1, bw=ladder[stream["ids"].index(m.group(1))])
        if f.get("index") is None or f.get("bw") is None:
            continue
        frags[f["index"]] = f  # the last download of an index wins
    idxs = sorted(frags)[:n_seg]
    bws = [frags[i]["bw"] for i in idxs]
    t0 = log["t0"]
    first_play = log["playing"][0]["t"] if log["playing"] else None
    startup = (first_play - t0) / 1000 if first_play else float("nan")
    stall = 0.0
    if first_play:
        for w in (w for w in log["waiting"] if w["t"] > first_play and w["pos"] < n_seg * dur - 1):
            nxt = [p["t"] for p in log["playing"] if p["t"] > w["t"]]
            if nxt:
                stall += (nxt[0] - w["t"]) / 1000
    times = []
    for i in idxs:
        f = frags[i]
        t = f.get("first") or f.get("start")
        times.append((t - t0) / 1000 if t else None)
    return _summary(bws, stall, startup) | {
        "qualities": [ladder.index(b) if b in ladder else min(range(len(ladder)), key=lambda q: abs(ladder[q] - b))
                      for b in bws], "times": times}


def simulate(player: str, stream: dict, trace) -> dict:
    from abrbench.algorithms import BBA, GuardedAlgorithm, HlsJs, Shaka
    from abrbench.sim.network import NetworkModel
    from abrbench.sim.player import default_config, run_session, vod_content
    from abrbench.sim.video import VideoManifest
    from abrbench.types import PlaybackMode

    video = VideoManifest(player, tuple(stream["ladder"]), stream["duration_s"], tuple(stream["sizes"]))
    # Shaka (StreamingEngine: stop when bufferedAhead >= bufferingGoal) and hls.js
    # (stream-controller: stop when bufferLen >= maxBufLen) request the next
    # segment while the buffer is below the goal, so they hold up to goal + one
    # segment. The simulator's cap stops when buffer + segment > cap (dash.js's
    # rule), so the cap is the goal plus one segment.
    goal = stream["max_buffer_s"]
    if player == "hlsjs":
        # hls.js getMaxBufferLength: max(8 * maxBufferSize / level bitrate,
        # maxBufferLength), capped at maxMaxBufferLength (defaults 60 MB, 30 s, 600 s).
        cfg = default_config(PlaybackMode.VOD, video.segment_duration_s, max_buffer_fn=lambda bps: min(
            max(8 * 60e6 / bps, goal), 600.0) + video.segment_duration_s)
    else:
        cfg = default_config(PlaybackMode.VOD, video.segment_duration_s,
                             max_buffer_s=goal + video.segment_duration_s)
    if player == "shaka":
        model = Shaka()
    else:
        # hls.js level-controller: with no configured default, the initial
        # estimate is the first variant listed in the master playlist, capped
        # at abrEwmaDefaultEstimateMax (5 Mbps).
        model = HlsJs(default_estimate_bps=min(stream["first_listed_bps"], 5e6))
    algo = GuardedAlgorithm(model, BBA())
    log = run_session(algo, vod_content(video), NetworkModel(trace, rtt_s=RTT_MS / 1000), config=cfg)
    done = [s for s in log.segments if not s.aborted]  # abandoned requests are re-requested
    bws = [s.bitrate_bps for s in done]
    return _summary(bws, sum(d for _, d in log.stalls), log.startup_delay_s) | {
        "abandonments": log.abandonments,
        "qualities": [s.quality for s in done],
        "times": [s.request_time_s + s.ttfb_s for s in done]}


def report(player: str, raw: dict) -> Path:
    cfg, stream = PLAYERS[player], raw["stream"]
    L = [f"# Real-world check: {cfg['label']} in Chrome vs the simulator", "",
         f"Real {cfg['label']} {raw.get('version') or ''} ({cfg['lib']}) with default settings plays the first "
         f"{stream['segments']} segments ({stream['segments'] * stream['duration_s']:.0f} s) of {stream['url']} in "
         f"headless Google Chrome over the real internet; Chrome's DevTools throttling replays a bench bandwidth "
         f"trace every 0.5 s and adds {RTT_MS} ms per request. The simulator runs `{cfg['model']}` on the same "
         f"trace with the stream's real segment sizes, {RTT_MS} ms RTT and the player's default buffer rule "
         f"({cfg['buffer_rule']}; the player requests while the buffer is below it). Ladder: " + ", ".join(f"{b / 1000:.0f}" for b in stream["ladder"]) +
         f" kbps; {stream['duration_s']:g} s segments.", "",
         "| Trace | Run | Bitrate kbps real / sim | Switches real / sim | Stall s real / sim | Startup s real / sim "
         "| QoE real / sim | Same quality |", "|---|---|---|---|---|---|---|---|"]
    for r in raw["runs"]:
        a, b = r["real"], r["sim"]
        n = min(len(a["qualities"]), len(b["qualities"]))
        same = sum(x == y for x, y in zip(a["qualities"][:n], b["qualities"][:n])) / max(1, n)
        within1 = sum(abs(x - y) <= 1 for x, y in zip(a["qualities"][:n], b["qualities"][:n])) / max(1, n)
        r["same"], r["within1"] = same, within1
        L.append(f"| {r['trace']} | {r['repeat']} | {a['avg_bitrate_kbps']:.0f} / {b['avg_bitrate_kbps']:.0f} | "
                 f"{a['switches']} / {b['switches']} | {a['stall_s']:.2f} / {b['stall_s']:.2f} | "
                 f"{a['startup_s']:.2f} / {b['startup_s']:.2f} | {a['qoe']:.2f} / {b['qoe']:.2f} | "
                 f"{same:.0%} exact, {within1:.0%} within one step |")
    md = ROOT / f"results/realworld_{player}.md"
    md.write_text("\n".join(L) + "\n")
    chart(player, raw, ROOT / f"results/realworld_{player}.png")
    return md


def chart(player: str, raw: dict, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from abrbench.report import AXIS, GRID, INK, INK_2, SERIES

    runs = [r for r in raw["runs"] if r["repeat"] == 0]
    ladder = raw["stream"]["ladder"]
    end = raw["stream"]["segments"] * raw["stream"]["duration_s"] + 60
    fig, axes = plt.subplots(len(runs), 1, figsize=(10, 2.6 * len(runs)), sharex=True, squeeze=False)
    for ax, r in zip(axes[:, 0], runs):
        tr = bench_trace(r["trace"], 0)
        ts = [i * 0.5 for i in range(int(end / 0.5))]
        ax.plot(ts, [tr.piece_at(t)[0] / 1000 for t in ts], color=AXIS, lw=1.2, drawstyle="steps-post",
                label="trace bandwidth")
        for who, color, label in (("sim", SERIES[0], "simulator model"), ("real", SERIES[1],
                                                                          f"real {PLAYERS[player]['label']}")):
            pts = [(x, ladder[y] / 1000) for x, y in zip(r[who]["times"], r[who]["qualities"]) if x is not None]
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color, lw=2, drawstyle="steps-post", label=label)
        ax.set_title(r["trace"], loc="left", color=INK, fontsize=10)
        ax.set_ylabel("kbps", color=INK_2)
        ax.set_ylim(0, max(ladder) / 1000 * 1.1)
        ax.grid(color=GRID, lw=0.8)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=INK_2, labelsize=9)
    axes[0, 0].legend(frameon=False, fontsize=9, ncol=3, loc="upper right")
    axes[-1, 0].set_xlabel("Session time (s); each segment's bitrate starts when its request starts "
                           "(Shaka) or its first byte arrives (hls.js)", color=INK_2)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--players", nargs="+", default=list(PLAYERS))
    ap.add_argument("--traces", nargs="+", default=["markov", "step_drop", "oscillation"])
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--resimulate", action="store_true",
                    help="keep the recorded real runs and only rerun the simulator and the report")
    args = ap.parse_args()
    if args.resimulate:
        for player in args.players:
            raw_path = ROOT / f"results/realworld_{player}_raw.json"
            raw = json.loads(raw_path.read_text())
            if player == "hlsjs" and "first_listed_bps" not in raw["stream"]:
                master = urllib.request.urlopen(HLS_MASTER, timeout=30).read().decode()
                raw["stream"]["first_listed_bps"] = int(re.findall(r"BANDWIDTH=(\d+)", master)[0])
            sims = {name: simulate(player, raw["stream"], bench_trace(name, 0)) for name in {r["trace"] for r in raw["runs"]}}
            for r in raw["runs"]:
                r["sim"] = sims[r["trace"]]
            raw_path.write_text(json.dumps(raw))
            print(report(player, raw))
        return
    for player in args.players:
        stream = PLAYERS[player]["stream"]()
        raw = {"stream": stream, "runs": []}
        raw_path = ROOT / f"results/realworld_{player}_raw.json"
        for name in args.traces:
            trace = bench_trace(name, 0)
            sim = simulate(player, stream, trace)
            for k in range(args.repeats):
                log = play(player, stream, trace)
                raw["version"] = log.get("version")
                real = real_metrics(log, stream)
                raw["runs"].append({"trace": name, "repeat": k, "real": real, "sim": sim,
                                    "timed_out": log["timed_out"], "log": log})
                print(f"{player} {name} #{k}: real qoe {real['qoe']:.2f} kbps {real['avg_bitrate_kbps']:.0f} "
                      f"stall {real['stall_s']:.2f} segs {real['segments']} | sim qoe {sim['qoe']:.2f} kbps "
                      f"{sim['avg_bitrate_kbps']:.0f} stall {sim['stall_s']:.2f}", flush=True)
                raw_path.write_text(json.dumps(raw))
        print(report(player, raw))


if __name__ == "__main__":
    main()
