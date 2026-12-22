"""Session metrics and QoE.

Core metrics (all modes): startup delay, average bitrate, number of stalls,
stall time, automatic switches, seek latency. Live adds latency (mean and
95th percentile); low-latency live adds the latency error against the target,
playback-rate changes and jumps to the live edge. Diagnostics (not in QoE):
mean join delay (every video/channel start), CDN hit ratio and TTFB on hits and
misses, aborted bytes, connections opened, connections broken by handovers.

QoE (Pensieve / MPC linear form), averaged per completed segment:
    sum(bitrate_Mbps) - 4.3 * stall_s - 4.3 * waiting_s
    - 1 * sum(|bitrate change| in Mbps)
waiting_s is every startup: the first join, later joins (swipes, channel
switches) and seek latencies. With no user events it is the startup delay.

Low-latency live subtracts a latency term from the per-segment score
(provisional weights, a bench choice; QoE is never compared across modes):
    LL live:  1.0 x mean |latency - target| (s) + 5 x mean |playback rate - 1|
Standard live has no latency term: without catch-up, latency above the target
is the sum of stalls (already penalised) and the viewer's own pauses and DVR
seeks (not the algorithm's doing), so latency is reported raw instead.

To check that rankings do not depend on the weights, every session is also
scored with the other two QoE variants of the Pensieve paper (Mao et al.,
SIGCOMM 2017), which differ in how bitrate turns into utility:
    qoe      ("lin"): q(R) = R in Mbps,            stall/wait weight 4.3
    qoe_log  ("log"): q(R) = ln(R / R_min),        stall/wait weight 2.66
    qoe_hd   ("hd"):  q(R) = 1,2,3,12,15,20 for the 300-4300 kbps ladder,
                      stall/wait weight 8 (rewards HD levels heavily)
Smoothness is |q(R_n+1) - q(R_n)| in each variant. The log and hd constants are
from the Pensieve paper and code as recalled; see project.md's to-verify list.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from abrbench.sim.player import SessionLog
from abrbench.types import PlaybackMode


@dataclass(frozen=True)
class QoEWeights:
    bitrate: float = 1.0
    rebuffer: float = 4.3  # Pensieve: top bitrate in Mbps
    startup: float = 4.3
    smooth: float = 1.0


HD_UTILITY_BY_KBPS = {300: 1, 750: 2, 1200: 3, 1850: 12, 2850: 15, 4300: 20}
LL_LATENCY_ERROR_W = 1.0
LL_RATE_W = 5.0


def qoe_score(kbps: list[float], stall_s: float, startup_s: float, utility, penalty: float,
              runs: list[list[float]] | None = None) -> float:
    """Per-segment QoE for a utility function q(kbps) and one stall/wait penalty.
    runs: consecutive-segment groups for smoothness (default: one group)."""
    groups = runs if runs is not None else [kbps]
    total_q = sum(utility(r) for r in kbps)
    smooth = 0.0
    for g in groups:
        q = [utility(r) for r in g]
        smooth += sum(abs(b - a) for a, b in zip(q, q[1:]))
    return (total_q - penalty * (stall_s + startup_s) - smooth) / max(len(kbps), 1)


@dataclass(frozen=True)
class SessionMetrics:
    startup_delay_s: float
    avg_bitrate_kbps: float
    rebuffer_count: int
    rebuffer_time_s: float
    switch_count: int  # automatic switches only; manual ones are logged separately
    seek_latency_s: float | None  # mean; None when the session had no seeks
    qoe: float
    qoe_log: float
    qoe_hd: float | None  # None when the ladder is not the 300-4300 kbps one
    join_delay_s: float | None = None  # mean startup over every video/channel join
    latency_mean_s: float | None = None  # live
    latency_p95_s: float | None = None
    latency_error_s: float | None = None  # mean |latency - target|
    rate_change_time_s: float | None = None  # time played at a rate other than 1
    rate_change_mean: float | None = None  # mean |rate - 1| over playing time
    live_edge_jumps: int | None = None
    cdn_hit_ratio: float = 1.0
    ttfb_hit_ms: float | None = None
    ttfb_miss_ms: float | None = None
    aborted_bytes_frac: float = 0.0
    connections: int = 0
    handover_breaks: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def _p95(xs):
    xs = sorted(xs)
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(math.ceil(0.95 * len(xs))) - 1)]


def compute_metrics(log: SessionLog, weights: QoEWeights = QoEWeights()) -> SessionMetrics:
    done = [s for s in log.segments if not s.aborted]
    if not done:
        raise ValueError("session has no completed segments")
    # Consecutive segments of the same video form one playback run.
    runs: list[list] = []
    for s in done:
        if runs and runs[-1][-1].video == s.video and runs[-1][-1].index + 1 == s.index:
            runs[-1].append(s)
        else:
            runs.append([s])
    switches = sum(1 for r in runs for a, b in zip(r, r[1:]) if a.quality != b.quality)
    kbps = [s.bitrate_bps / 1000 for s in done]
    run_kbps = [[s.bitrate_bps / 1000 for s in r] for r in runs]
    stall_s = sum(d for _, d in log.stalls)
    startup = log.startup_delay_s or 0.0
    waiting = (sum(log.joins) if log.joins else startup) + sum(log.seeks)

    lin = qoe_score(kbps, stall_s, 0.0, lambda r: weights.bitrate * r / 1000, weights.rebuffer, run_kbps)
    lin -= weights.startup * waiting / len(kbps)
    ladder_kbps = [b / 1000 for b in log.bitrates_bps] or [min(kbps)]
    r_min = ladder_kbps[0]
    q_log = qoe_score(kbps, stall_s, waiting, lambda r: math.log(r / r_min), 2.66, run_kbps)
    q_hd = None
    if sorted(round(r) for r in ladder_kbps) == sorted(HD_UTILITY_BY_KBPS):
        q_hd = qoe_score(kbps, stall_s, waiting, lambda r: HD_UTILITY_BY_KBPS[round(r)], 8.0, run_kbps)

    live = log.mode != PlaybackMode.VOD
    lat_mean = lat_p95 = lat_err = None
    rate_time = rate_mean = jumps = None
    if live:
        samples = log.latency_samples
        target = log.target_latency_s or 0.0
        lat_mean, lat_p95 = _mean(samples), _p95(samples)
        lat_err = _mean(abs(x - target) for x in samples)
        rate_time = log.rate_change_time_s
        rate_mean = log.rate_dev_integral / log.playing_time_s if log.playing_time_s > 0 else 0.0
        jumps = log.live_edge_jumps
        penalty = 0.0
        if log.mode == PlaybackMode.LL_LIVE:
            penalty = LL_LATENCY_ERROR_W * (lat_err or 0.0) + LL_RATE_W * rate_mean
        lin -= penalty
        q_log -= penalty
        if q_hd is not None:
            q_hd -= penalty

    hits = [s.ttfb_s for s in done if s.cdn_hit]
    misses = [s.ttfb_s for s in done if not s.cdn_hit]
    return SessionMetrics(
        startup_delay_s=startup,
        avg_bitrate_kbps=sum(kbps) / len(kbps),
        rebuffer_count=len(log.stalls),
        rebuffer_time_s=stall_s,
        switch_count=switches,
        seek_latency_s=_mean(log.seeks),
        qoe=lin,
        qoe_log=q_log,
        qoe_hd=q_hd,
        join_delay_s=_mean(log.joins),
        latency_mean_s=lat_mean,
        latency_p95_s=lat_p95,
        latency_error_s=lat_err,
        rate_change_time_s=rate_time,
        rate_change_mean=rate_mean,
        live_edge_jumps=jumps,
        cdn_hit_ratio=len(hits) / len(done),
        ttfb_hit_ms=_mean(hits) * 1000 if hits else None,
        ttfb_miss_ms=_mean(misses) * 1000 if misses else None,
        aborted_bytes_frac=log.aborted_bytes / log.total_bytes if log.total_bytes else 0.0,
        connections=log.connections,
        handover_breaks=log.handover_breaks,
    )
