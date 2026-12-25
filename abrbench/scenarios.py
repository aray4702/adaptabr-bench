"""Scenario catalog for the test matrix (project.md, Section 3).

Five dimensions: playback mode x user behaviour x network x CDN x protocol.
Everything here is synthetic and seeded, except `real_4g` (the Ghent logs,
when downloaded). Numbers are chosen to be representative, not measured;
project.md lists them as to-verify.

Bandwidth is kept at the scale of the 0.3-4.3 Mbps ladder (baseline about
3.5 Mbps), so that conditions change which quality is sustainable.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable

from abrbench import traces
from abrbench.sim.cdn import AllHitCdn, CdnModel, ParametricCdn
from abrbench.sim.network import BandwidthTrace, NetworkModel
from abrbench.sim.player import Content, live_content, vod_content
from abrbench.sim.protocol import LL_ONLY, PROTOCOLS, ProtocolModel
from abrbench.sim.video import synthetic_vod
from abrbench.types import PlaybackMode, UserEvent, UserEventType

VOD, LIVE, LL = PlaybackMode.VOD, PlaybackMode.LIVE, PlaybackMode.LL_LIVE
GRID_S = 0.5
DURATION_S = 600.0
REAL_TRACE_DIR = Path(__file__).resolve().parent.parent / "data" / "belgium_4g" / "raw"


# ---- bandwidth helpers -------------------------------------------------------
def _grid(seed_key: str, mean_bps: float = 3.5e6, spread: float = 0.2, period_s: float = 5.0) -> list[float]:
    """Baseline: a new level every period, mean x (1 +/- spread)."""
    rng = random.Random(seed_key)
    n = int(DURATION_S / GRID_S)
    per = int(period_s / GRID_S)
    out = []
    level = mean_bps
    for k in range(n):
        if k % per == 0:
            level = mean_bps * (1 + rng.uniform(-spread, spread))
        out.append(level)
    return out


def _scale(bw: list[float], start: float, end: float, factor: float) -> None:
    for k in range(int(start / GRID_S), min(len(bw), int(end / GRID_S))):
        bw[k] *= factor


def _set(bw: list[float], start: float, end: float, value: float) -> None:
    for k in range(int(start / GRID_S), min(len(bw), int(end / GRID_S))):
        bw[k] = value


def _trace(name: str, bw: list[float]) -> BandwidthTrace:
    times, vals = [], []
    for k, v in enumerate(bw):
        if not vals or v != vals[-1]:
            times.append(k * GRID_S)
            vals.append(v)
    return BandwidthTrace(name, tuple(times), tuple(vals), len(bw) * GRID_S)


@lru_cache(maxsize=1)
def _real_traces():
    if not REAL_TRACE_DIR.is_dir():
        return ()
    return tuple(traces.ghent_4g_traces(str(REAL_TRACE_DIR)))


# ---- network scenarios ---------------------------------------------------------
@dataclass(frozen=True)
class NetworkScenario:
    name: str
    category: str
    build: Callable[[int], NetworkModel]


def _n(name: str, trace: BandwidthTrace, **kw) -> NetworkModel:
    return NetworkModel(trace, label=name, **kw)


def _step_up(seed):
    rng = random.Random(f"step_up/{seed}")
    bw = _grid(f"step_up/{seed}", mean_bps=rng.uniform(0.6e6, 1.2e6), spread=0.1)
    t = rng.uniform(30, 90)
    _scale(bw, t, DURATION_S, rng.uniform(3.5, 5.0))
    return _n("step_up", _trace("step_up", bw))


def _ramp_down(seed):
    rng = random.Random(f"ramp/{seed}")
    bw = _grid(f"ramp/{seed}", mean_bps=4.0e6, spread=0.1)
    t0 = rng.uniform(20, 50)
    for k in range(len(bw)):
        t = k * GRID_S
        if t0 <= t < t0 + 60:
            bw[k] *= 1 - 0.8 * (t - t0) / 60
        elif t0 + 60 <= t < t0 + 120:
            bw[k] *= 0.2 + 0.8 * (t - t0 - 60) / 60
    return _n("ramp_down", _trace("ramp_down", bw))


def _real_4g(seed):
    real = _real_traces()
    if not real:
        raise FileNotFoundError("real_4g needs data/belgium_4g/raw (scripts/fetch_belgium_4g.py)")
    return _n("real_4g", real[(seed * 7 + 3) % len(real)])


def _windows(seed_key: str, every=(50, 80), length=(20, 40), start=(15, 40)):
    rng = random.Random(seed_key)
    t = rng.uniform(*start)
    out = []
    while t < DURATION_S:
        dur = rng.uniform(*length)
        out.append((t, t + dur))
        t += dur + rng.uniform(*every)
    return out


def _competing(seed, bloat: bool):
    # One bulk TCP flow shares the link during each window. The trace stays the
    # full link; the transport model decides the response's share (half, in
    # simulator 0.2.0). Windows are aligned to the 0.5 s grid.
    key = f"congestion/{seed}"
    bw = _grid(key)
    wins = _windows(key)
    comp = tuple(p for a, b in wins for p in ((int(a / GRID_S) * GRID_S, 1.0), (int(b / GRID_S) * GRID_S, 0.0)))
    name = "bufferbloat" if bloat else "competing_flow"
    queue = tuple(p for a, b in wins for p in ((a, 0.4), (b, 0.0))) if bloat else None
    return _n(name, _trace(name, bw), queue_delay_pieces=queue, competing_pieces=comp, competing_deep=bloat)


def _outage(seed, kind: str):
    rng = random.Random(f"outage/{kind}/{seed}")
    bw = _grid(f"outage/{kind}/{seed}")
    if kind == "short":
        t = rng.uniform(20, 60)
        _set(bw, t, t + 2, 0.0)
    elif kind == "long":
        t = rng.uniform(30, 90)
        _set(bw, t, t + 15, 0.0)
    else:
        t = rng.uniform(5, 15)
        while t < DURATION_S:
            _set(bw, t, t + 1, 0.0)
            t += 15
    name = f"outage_{kind}"
    return _n(name, _trace(name, bw))


def _loss(seed, kind: str):
    bw = _grid(f"loss/{kind}/{seed}")
    if kind == "bursty":
        # Gilbert-Elliott-style: mostly 0.1% loss, with 1-3 s bursts of 15%.
        rng = random.Random(f"ge/{seed}")
        pieces, t = [(0.0, 0.001)], rng.uniform(5, 15)
        while t < DURATION_S:
            d = rng.uniform(1, 3)
            pieces += [(t, 0.15), (t + d, 0.001)]
            t += d + rng.uniform(8, 20)
        loss = tuple(pieces)
        name = "loss_bursty"
    else:
        p = {"1pct": 0.01, "3pct": 0.03}[kind]
        loss = ((0.0, p),)
        name = f"loss_{kind}"
    return _n(name, _trace(name, bw), loss_pieces=loss)


def _reorder(seed):
    return _n("reorder_5pct", _trace("reorder_5pct", _grid(f"reorder/{seed}")), reorder_rate=0.05)


def _rtt(seed, kind: str):
    bw = _grid(f"rtt/{kind}/{seed}")
    if kind == "high":
        return _n("rtt_200ms", _trace("rtt_200ms", bw), rtt_s=0.2)
    return _n("rtt_jitter", _trace("rtt_jitter", bw), rtt_s=0.08, jitter_s=0.1)


def _satellite(seed, kind: str):
    if kind == "geo":
        bw = _grid(f"geo/{seed}", mean_bps=4.0e6, spread=0.1)
        return _n("geo_satellite", _trace("geo_satellite", bw), rtt_s=0.6)
    if kind == "leo":
        # Satellite reconfiguration every 15 s: a short outage and an RTT spike.
        rng = random.Random(f"leo/{seed}")
        bw = _grid(f"leo/{seed}", mean_bps=4.0e6, spread=0.3)
        rtt, t = [(0.0, 0.04)], rng.uniform(0, 15)
        while t < DURATION_S:
            _set(bw, t, t + 0.5, 0.0)
            rtt += [(t, 0.12), (t + 1.5, 0.04)]
            t += 15
        return _n("leo_satellite", _trace("leo_satellite", bw), rtt_pieces=tuple(rtt))
    bw = _grid(f"longhaul/{seed}")
    return _n("long_haul", _trace("long_haul", bw), rtt_s=0.25)


def _handover(seed, kind: str):
    rng = random.Random(f"handover/{kind}/{seed}")
    if kind == "mmwave":
        bw = _grid(f"mmwave/{seed}", mean_bps=6.0e6, spread=0.2)
        t = rng.uniform(10, 25)
        while t < DURATION_S:
            _set(bw, t, t + rng.uniform(2, 5), 0.5e6)
            t += rng.uniform(15, 30)
        return _n("mmwave_blockage", _trace("mmwave_blockage", bw), rtt_s=0.02)
    h = rng.uniform(30, 60)
    outage = 1.5
    lte = _grid(f"lte/{seed}", mean_bps=2.0e6, spread=0.3)
    wifi = _grid(f"wifi/{seed}", mean_bps=6.0e6, spread=0.2)
    first, second = (lte, wifi) if kind == "lte_to_wifi" else (wifi, lte)
    rtt_first, rtt_second = (0.06, 0.02) if kind == "lte_to_wifi" else (0.02, 0.06)
    k = int(h / GRID_S)
    bw = first[:k] + second[k:]
    _set(bw, h, h + outage, 0.0)
    name = kind
    return _n(name, _trace(name, bw), rtt_s=rtt_first, rtt_pieces=((h, rtt_second),),
              handovers=((h, outage),))


def _combined(seed):
    bw = _grid(f"geo_loss/{seed}", mean_bps=4.0e6, spread=0.1)
    return _n("geo_loss_1pct", _trace("geo_loss_1pct", bw), rtt_s=0.6, loss_pieces=((0.0, 0.01),))


def _wrap(fn, name):
    return lambda seed: _n(name, fn(seed=seed))


NETWORKS: dict[str, NetworkScenario] = {s.name: s for s in [
    NetworkScenario("step_drop", "dynamic", _wrap(traces.step_drop, "step_drop")),
    NetworkScenario("step_up", "dynamic", _step_up),
    NetworkScenario("oscillation", "dynamic", _wrap(traces.oscillation, "oscillation")),
    NetworkScenario("markov", "dynamic", lambda seed: _n("markov", traces.markov(seed=seed))),
    NetworkScenario("ramp_down", "dynamic", _ramp_down),
    NetworkScenario("real_4g", "dynamic", _real_4g),
    NetworkScenario("competing_flow", "congestion", lambda s: _competing(s, False)),
    NetworkScenario("bufferbloat", "congestion", lambda s: _competing(s, True)),
    NetworkScenario("outage_short", "outage", lambda s: _outage(s, "short")),
    NetworkScenario("outage_long", "outage", lambda s: _outage(s, "long")),
    NetworkScenario("outage_recurring", "outage", lambda s: _outage(s, "recurring")),
    NetworkScenario("loss_1pct", "loss", lambda s: _loss(s, "1pct")),
    NetworkScenario("loss_3pct", "loss", lambda s: _loss(s, "3pct")),
    NetworkScenario("loss_bursty", "loss", lambda s: _loss(s, "bursty")),
    NetworkScenario("reorder_5pct", "reorder", _reorder),
    NetworkScenario("rtt_200ms", "rtt", lambda s: _rtt(s, "high")),
    NetworkScenario("rtt_jitter", "rtt", lambda s: _rtt(s, "jitter")),
    NetworkScenario("geo_satellite", "long_rtt", lambda s: _satellite(s, "geo")),
    NetworkScenario("leo_satellite", "long_rtt", lambda s: _satellite(s, "leo")),
    NetworkScenario("long_haul", "long_rtt", lambda s: _satellite(s, "longhaul")),
    NetworkScenario("lte_to_wifi", "handover", lambda s: _handover(s, "lte_to_wifi")),
    NetworkScenario("wifi_to_lte", "handover", lambda s: _handover(s, "wifi_to_lte")),
    NetworkScenario("mmwave_blockage", "handover", lambda s: _handover(s, "mmwave")),
    NetworkScenario("geo_loss_1pct", "combined", _combined),
]}

CDN_NETWORKS = ["markov", "real_4g", "bufferbloat", "loss_1pct"]
PROTOCOL_NETWORKS = ["markov", "loss_1pct", "loss_3pct", "loss_bursty", "reorder_5pct", "geo_satellite",
                     "leo_satellite", "long_haul", "lte_to_wifi", "wifi_to_lte", "mmwave_blockage"]


# ---- CDN conditions ----------------------------------------------------------
def _cdn_catalog() -> dict[str, tuple[tuple[PlaybackMode, ...], Callable[[], CdnModel]]]:
    allm, livem = (VOD, LIVE, LL), (LIVE, LL)
    return {
        "all_hit": (allm, AllHitCdn),
        "low_hit_rate": (allm, lambda: ParametricCdn(name="low_hit_rate", hit_prob=0.5)),
        "cold_cache": (allm, lambda: ParametricCdn(name="cold_cache", hit_prob=0.95, cold_hit_prob=0.1,
                                                   warmup_s=90.0)),
        "top_quality_cold": (allm, lambda: ParametricCdn(name="top_quality_cold",
                                                         hit_prob=(0.98, 0.95, 0.9, 0.7, 0.4, 0.2))),
        "tiered_shield": (allm, lambda: ParametricCdn(name="tiered_shield", hit_prob=0.5, shield_hit_prob=0.9)),
        "slow_origin": (allm, lambda: ParametricCdn(name="slow_origin", hit_prob=0.7, miss_delay_s=0.5,
                                                    miss_rate_cap_bps=2.0e6)),
        "overloaded_edge": (allm, lambda: ParametricCdn(name="overloaded_edge",
                                                        overload=(30.0, 60.0, 1.5e6, 0.1))),
        "node_failure": (allm, lambda: ParametricCdn(name="node_failure", failure=(60.0, 10.0))),
        "errors_5xx": (allm, lambda: ParametricCdn(name="errors_5xx", error_prob=0.02)),
        "live_edge_miss": (livem, lambda: ParametricCdn(name="live_edge_miss", live_edge_miss_s=1.0,
                                                        miss_delay_s=0.2)),
        "live_edge_slow_origin": (livem, lambda: ParametricCdn(name="live_edge_slow_origin",
                                                               live_edge_miss_s=1.0, miss_delay_s=0.5,
                                                               miss_rate_cap_bps=2.0e6)),
        "no_chunked_cdn": ((LL,), lambda: ParametricCdn(name="no_chunked_cdn", chunked=False)),
    }


CDNS = _cdn_catalog()


def cdn_for(name: str) -> CdnModel:
    return CDNS[name][1]()


def cdns_for_mode(mode: PlaybackMode) -> list[str]:
    return [n for n, (modes, _) in CDNS.items() if mode in modes and n != "all_hit"]


def protocol_for(name: str) -> ProtocolModel:
    return PROTOCOLS[name]()


def protocols_for_mode(mode: PlaybackMode) -> list[str]:
    return [p for p in PROTOCOLS if p != "http/1.1" and (mode == LL or p not in LL_ONLY)]


# ---- user behaviours -----------------------------------------------------------
@dataclass(frozen=True)
class Behaviour:
    name: str
    mode: PlaybackMode
    build: Callable[[int], tuple[Content, tuple[UserEvent, ...], dict]]  # content, events, config overrides


def _vod_video(seed):
    return synthetic_vod(seed=seed)


def _b_continuous_vod(seed):
    return vod_content(_vod_video(seed)), (), {}


def _b_occasional_seek(seed):
    rng = random.Random(f"seek/{seed}")
    ev = (UserEvent(rng.uniform(20, 50), UserEventType.SEEK, rng.uniform(80, 120)),
          UserEvent(rng.uniform(90, 120), UserEventType.SEEK, rng.uniform(140, 170)))
    return vod_content(_vod_video(seed)), ev, {}


def _b_repeated_seek(seed):
    rng = random.Random(f"rseek/{seed}")
    t, ev = rng.uniform(15, 25), []
    for _ in range(6):
        ev.append(UserEvent(t, UserEventType.SEEK, rng.uniform(0, 180)))
        t += rng.uniform(5, 12)
    return vod_content(_vod_video(seed)), tuple(ev), {}


def _b_long_pause(seed):
    rng = random.Random(f"pause/{seed}")
    return vod_content(_vod_video(seed)), (UserEvent(rng.uniform(20, 60), UserEventType.PAUSE, 90.0),), {}


def _b_swipe(seed):
    rng = random.Random(f"swipe/{seed}")
    videos = tuple(synthetic_vod(num_segments=5, seed=seed * 31 + k) for k in range(12))
    t, ev = 0.0, []
    for _ in range(len(videos) - 1):
        t += rng.uniform(3, 18)
        ev.append(UserEvent(t, UserEventType.SWIPE_AWAY))
    content = Content(VOD, videos, name=f"short_videos_s{seed}")
    return content, tuple(ev), {"session_s": t + rng.uniform(3, 18)}


def _live(mode):
    def continuous(seed):
        return live_content(mode, seed=seed), (), {}

    def pause(seed):
        rng = random.Random(f"lpause/{mode.value}/{seed}")
        length = 30.0 if mode == LIVE else 5.0
        return live_content(mode, seed=seed), (UserEvent(rng.uniform(30, 90), UserEventType.PAUSE, length),), {}

    def dvr_seek(seed):
        rng = random.Random(f"dvr/{seed}")
        return live_content(mode, seed=seed), (UserEvent(rng.uniform(40, 80), UserEventType.SEEK, 60.0),), {}

    def channel_switch(seed):
        rng = random.Random(f"chan/{mode.value}/{seed}")
        t, ev = 0.0, []
        while True:
            t += rng.uniform(15, 40)
            if t > 170:
                break
            ev.append(UserEvent(t, UserEventType.CHANNEL_SWITCH))
        return live_content(mode, seed=seed, channels=4), tuple(ev), {}

    return continuous, pause, dvr_seek, channel_switch


_lc, _lp, _ld, _ls = _live(LIVE)
_llc, _llp, _, _lls = _live(LL)

BEHAVIOURS: dict[tuple[PlaybackMode, str], Behaviour] = {(b.mode, b.name): b for b in [
    Behaviour("continuous", VOD, _b_continuous_vod),
    Behaviour("occasional_seek", VOD, _b_occasional_seek),
    Behaviour("repeated_seek", VOD, _b_repeated_seek),
    Behaviour("long_pause", VOD, _b_long_pause),
    Behaviour("short_video_swipe", VOD, _b_swipe),
    Behaviour("continuous", LIVE, _lc),
    Behaviour("pause_behind_edge", LIVE, _lp),
    Behaviour("dvr_seek_back", LIVE, _ld),
    Behaviour("channel_switch", LIVE, _ls),
    Behaviour("continuous", LL, _llc),
    Behaviour("short_pause_catch_up", LL, _llp),
    Behaviour("channel_switch", LL, _lls),
]}

# The two behaviours used in the CDN and protocol parts: steady state, and
# repeated startups.
SECONDARY_BEHAVIOURS = {VOD: ("continuous", "short_video_swipe"), LIVE: ("continuous", "channel_switch"),
                        LL: ("continuous", "channel_switch")}


# ---- the reduced matrix ----------------------------------------------------------
@dataclass(frozen=True)
class Case:
    part: str  # core | cdn | protocol
    mode: PlaybackMode
    behaviour: str
    network: str
    cdn: str = "all_hit"
    protocol: str = "http/1.1"


def matrix_cases(modes=(VOD, LIVE, LL), networks: list[str] | None = None) -> list[Case]:
    """The reduced plan: every mode x behaviour x network with default CDN and
    protocol; CDN conditions on 4 representative networks; protocol setups on
    the 11 protocol-sensitive networks. CDN and protocol parts use 2 behaviours."""
    have_real = bool(_real_traces())
    nets = [n for n in (networks or NETWORKS) if have_real or n != "real_4g"]
    cases = []
    for mode in modes:
        for (m, b) in BEHAVIOURS:
            if m == mode:
                cases += [Case("core", mode, b, n) for n in nets]
        for b in SECONDARY_BEHAVIOURS[mode]:
            for c in cdns_for_mode(mode):
                cases += [Case("cdn", mode, b, n, cdn=c) for n in CDN_NETWORKS if n in nets]
            for p in protocols_for_mode(mode):
                cases += [Case("protocol", mode, b, n, protocol=p) for n in PROTOCOL_NETWORKS if n in nets]
    return cases
