"""The six VOD metrics plus a linear QoE score.

QoE (Pensieve / MPC linear form), averaged per segment:
    sum(bitrate_Mbps) - rebuffer_w * stall_s - startup_w * startup_s
    - smooth_w * sum(|bitrate change| in Mbps)
Raw metrics are always reported next to it; the weights are a choice.

To check that rankings do not depend on that choice, every session is also
scored with the three QoE variants of the Pensieve paper (Mao et al., SIGCOMM
2017), which differ in how bitrate turns into utility:
    qoe      ("lin"): q(R) = R in Mbps,            stall/startup weight 4.3
    qoe_log  ("log"): q(R) = ln(R / R_min),        stall/startup weight 2.66
    qoe_hd   ("hd"):  q(R) = 1,2,3,12,15,20 for the 300-4300 kbps ladder,
                      stall/startup weight 8 (rewards HD levels heavily)
Smoothness is |q(R_n+1) - q(R_n)| in each variant. The log and hd constants are
from the Pensieve paper and code as recalled; see project.md's to-verify list.
"""

from __future__ import annotations

import math

from dataclasses import asdict, dataclass

from abrbench.sim.player import SessionLog


@dataclass(frozen=True)
class QoEWeights:
    bitrate: float = 1.0
    rebuffer: float = 4.3  # Pensieve: top bitrate in Mbps
    startup: float = 4.3
    smooth: float = 1.0


HD_UTILITY_BY_KBPS = {300: 1, 750: 2, 1200: 3, 1850: 12, 2850: 15, 4300: 20}


def qoe_score(kbps: list[float], stall_s: float, startup_s: float, utility, penalty: float) -> float:
    """Per-segment QoE for a utility function q(kbps) and one stall/startup penalty."""
    q = [utility(r) for r in kbps]
    smooth = sum(abs(b - a) for a, b in zip(q, q[1:]))
    return (sum(q) - penalty * (stall_s + startup_s) - smooth) / len(q)


@dataclass(frozen=True)
class SessionMetrics:
    startup_delay_s: float
    avg_bitrate_kbps: float
    rebuffer_count: int
    rebuffer_time_s: float
    switch_count: int  # automatic switches only; manual ones are logged separately
    seek_latency_s: float | None  # None until user events are simulated
    qoe: float
    qoe_log: float
    qoe_hd: float | None  # None when the ladder is not the 300-4300 kbps one

    def as_dict(self) -> dict:
        return asdict(self)


def compute_metrics(log: SessionLog, weights: QoEWeights = QoEWeights()) -> SessionMetrics:
    segs = log.segments
    if not segs:
        raise ValueError("session has no segments")
    mbps = [s.bitrate_bps / 1e6 for s in segs]
    switches = sum(1 for a, b in zip(segs, segs[1:]) if a.quality != b.quality)
    smooth = sum(abs(b - a) for a, b in zip(mbps, mbps[1:]))
    rebuffer_time = sum(d for _, d in log.stalls)
    startup = log.startup_delay_s or 0.0
    qoe_total = (
        weights.bitrate * sum(mbps)
        - weights.rebuffer * rebuffer_time
        - weights.startup * startup
        - weights.smooth * smooth
    )
    kbps = [s.bitrate_bps / 1000 for s in segs]
    ladder_kbps = [b / 1000 for b in log.bitrates_bps] or [min(kbps)]
    r_min = ladder_kbps[0]
    qoe_log = qoe_score(kbps, rebuffer_time, startup, lambda r: math.log(r / r_min), 2.66)
    qoe_hd = None
    if sorted(round(r) for r in ladder_kbps) == sorted(HD_UTILITY_BY_KBPS):
        qoe_hd = qoe_score(kbps, rebuffer_time, startup, lambda r: HD_UTILITY_BY_KBPS[round(r)], 8.0)
    return SessionMetrics(
        startup_delay_s=startup,
        avg_bitrate_kbps=sum(s.bitrate_bps for s in segs) / len(segs) / 1000,
        rebuffer_count=len(log.stalls),
        rebuffer_time_s=rebuffer_time,
        switch_count=switches,
        seek_latency_s=None,
        qoe=qoe_total / len(segs),
        qoe_log=qoe_log,
        qoe_hd=qoe_hd,
    )
