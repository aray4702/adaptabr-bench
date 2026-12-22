"""Chunk-level network model: a piecewise-constant bandwidth trace plus RTT.

Outages are pieces with zero bandwidth. Traces loop when a session outlasts
them. Packet loss, reordering and congestion control are not modelled at this
level; see the packet-level layer in project.md.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass


@dataclass(frozen=True)
class BandwidthTrace:
    name: str
    times_s: tuple[float, ...]  # start of each piece; first is 0, strictly increasing
    bandwidth_bps: tuple[float, ...]
    duration_s: float

    def __post_init__(self) -> None:
        if not self.times_s or self.times_s[0] != 0:
            raise ValueError("trace must start at t=0")
        if len(self.times_s) != len(self.bandwidth_bps):
            raise ValueError("times and bandwidths differ in length")
        if any(b <= a for a, b in zip(self.times_s, self.times_s[1:])):
            raise ValueError("trace times must be strictly increasing")
        if self.duration_s <= self.times_s[-1]:
            raise ValueError("duration must extend past the last piece start")
        if any(b < 0 for b in self.bandwidth_bps):
            raise ValueError("bandwidth cannot be negative")
        if all(b == 0 for b in self.bandwidth_bps):
            raise ValueError("trace has no bandwidth at all")

    def piece_at(self, t: float) -> tuple[float, float]:
        """(bandwidth at t, absolute time the current piece ends)."""
        cycle = int(t // self.duration_s)
        base = cycle * self.duration_s
        local = t - base
        i = bisect.bisect_right(self.times_s, local) - 1
        end_local = self.times_s[i + 1] if i + 1 < len(self.times_s) else self.duration_s
        return self.bandwidth_bps[i], base + end_local


@dataclass(frozen=True)
class NetworkModel:
    trace: BandwidthTrace
    rtt_s: float = 0.08

    def transfer_end(self, start_s: float, size_bytes: float, rate_cap_bps: float | None = None) -> float:
        """Time the last byte arrives when the first byte leaves at start_s."""
        remaining = size_bytes * 8.0
        t = start_s
        for _ in range(10_000_000):
            if remaining <= 0:
                return t
            bw, end = self.trace.piece_at(t)
            if end <= t:  # float edge at a piece boundary
                end = t + 1e-9
            if rate_cap_bps is not None:
                bw = min(bw, rate_cap_bps)
            if bw <= 0:
                t = end
                continue
            capacity = bw * (end - t)
            if capacity >= remaining:
                return t + remaining / bw
            remaining -= capacity
            t = end
        raise RuntimeError("transfer did not finish; check the trace")
