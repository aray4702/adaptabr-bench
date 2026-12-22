"""The six VOD metrics plus a linear QoE score.

QoE (Pensieve / MPC linear form), averaged per segment:
    sum(bitrate_Mbps) - rebuffer_w * stall_s - startup_w * startup_s
    - smooth_w * sum(|bitrate change| in Mbps)
Raw metrics are always reported next to it; the weights are a choice.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from abrbench.sim.player import SessionLog


@dataclass(frozen=True)
class QoEWeights:
    bitrate: float = 1.0
    rebuffer: float = 4.3  # Pensieve: top bitrate in Mbps
    startup: float = 4.3
    smooth: float = 1.0


@dataclass(frozen=True)
class SessionMetrics:
    startup_delay_s: float
    avg_bitrate_kbps: float
    rebuffer_count: int
    rebuffer_time_s: float
    switch_count: int  # automatic switches only; manual ones are logged separately
    seek_latency_s: float | None  # None until user events are simulated
    qoe: float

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
    return SessionMetrics(
        startup_delay_s=startup,
        avg_bitrate_kbps=sum(s.bitrate_bps for s in segs) / len(segs) / 1000,
        rebuffer_count=len(log.stalls),
        rebuffer_time_s=rebuffer_time,
        switch_count=switches,
        seek_latency_s=None,
        qoe=qoe_total / len(segs),
    )
