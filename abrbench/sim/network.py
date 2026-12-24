"""Chunk-level network model.

A piecewise-constant bandwidth trace (outages are zero-bandwidth pieces) plus
optional time-varying conditions that the chunk-level layer can only
approximate:

* RTT: base RTT, optional RTT pieces, per-request jitter.
* Queueing delay (bufferbloat): extra RTT under congestion. Loss-based
  congestion control (Cubic) fills the queue; BBR mostly does not (see
  protocol.py).
* Packet loss and reordering: turned into a throughput cap by the protocol
  model (Mathis et al. for Cubic).
* Handovers: (time, outage) events. The outage itself is a zero piece in the
  bandwidth trace; the event also breaks TCP connections (QUIC can migrate).
* Competing traffic: periods when one bulk TCP flow shares the link. The
  trace stays the full link; how much of it a response gets depends on its
  transport (see transport.py). `competing_deep` marks a deep (400 ms) queue.

Bandwidth traces loop when a session outlasts them; the other pieces are in
absolute session time and hold their last value.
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


Pieces = tuple[tuple[float, float], ...]  # ((start_s, value), ...), ascending


def _piece_value(pieces: Pieces | None, t: float, default: float) -> float:
    if not pieces:
        return default
    starts = [p[0] for p in pieces]
    i = bisect.bisect_right(starts, t) - 1
    return pieces[i][1] if i >= 0 else default


@dataclass(frozen=True)
class NetworkModel:
    trace: BandwidthTrace
    rtt_s: float = 0.08
    rtt_pieces: Pieces | None = None  # overrides rtt_s from each start time
    jitter_s: float = 0.0  # uniform extra RTT per request, 0..jitter_s
    queue_delay_pieces: Pieces | None = None  # bufferbloat: extra RTT with a full queue
    loss_pieces: Pieces | None = None  # packet loss rate
    reorder_rate: float = 0.0
    handovers: tuple[tuple[float, float], ...] = ()  # (time_s, outage_s)
    competing_pieces: Pieces | None = None  # 1.0 while a bulk flow shares the link
    competing_deep: bool = False
    label: str = ""  # scenario name for reports

    @property
    def name(self) -> str:
        return self.label or self.trace.name

    def base_rtt_at(self, t: float) -> float:
        return _piece_value(self.rtt_pieces, t, self.rtt_s)

    def queue_delay_at(self, t: float) -> float:
        return _piece_value(self.queue_delay_pieces, t, 0.0)

    def loss_at(self, t: float) -> float:
        return _piece_value(self.loss_pieces, t, 0.0)

    def bandwidth_at(self, t: float) -> float:
        return self.trace.piece_at(t)[0]

    def next_loss_change(self, t: float) -> float:
        """Start of the next loss piece after t (inf if none)."""
        for start, _ in self.loss_pieces or ():
            if start > t + 1e-12:
                return start
        return float("inf")

    def competing_state(self, t: float) -> tuple[bool, float]:
        """(a bulk flow shares the link at t, time that next changes)."""
        if not self.competing_pieces:
            return False, float("inf")
        active = _piece_value(self.competing_pieces, t, 0.0) > 0
        for start, _ in self.competing_pieces:
            if start > t + 1e-12:
                return active, start
        return active, float("inf")

    def fair_share_at(self, t: float) -> float:
        """Bandwidth a flow gets if it splits the link evenly with competing traffic."""
        return self.bandwidth_at(t) * (0.5 if self.competing_state(t)[0] else 1.0)

    def _step(self, t: float, rate_cap) -> tuple[float, float]:
        """(rate, end of the interval it holds for) at t. rate_cap is None, a
        number, or a function of time. The function returns a cap, or a
        (cap, valid until) pair; either way it is re-evaluated at every loss,
        competing-traffic and bandwidth piece boundary."""
        bw, end = self.trace.piece_at(t)
        if end <= t:  # float edge at a piece boundary
            end = t + 1e-9
        if callable(rate_cap):
            end = min(end, self.next_loss_change(t))
            if self.competing_pieces:
                end = min(end, self.competing_state(t)[1])
            cap = rate_cap(t)
            if isinstance(cap, tuple):
                cap, until = cap
                if until <= t:
                    until = t + 1e-9
                end = min(end, until)
        else:
            cap = rate_cap
        if cap is not None:
            bw = min(bw, cap)
        return bw, end

    def handovers_between(self, a: float, b: float) -> list[tuple[float, float]]:
        """Handovers with a < time <= b."""
        return [h for h in self.handovers if a < h[0] <= b]

    def transfer_end(self, start_s: float, size_bytes: float, rate_cap_bps=None) -> float:
        """Time the last byte arrives when the first byte leaves at start_s.
        rate_cap_bps: None, a number, or a function of time (see _step)."""
        remaining = size_bytes * 8.0
        t = start_s
        for _ in range(10_000_000):
            if remaining <= 0:
                return t
            bw, end = self._step(t, rate_cap_bps)
            if bw <= 0:
                t = end
                continue
            capacity = bw * (end - t)
            if capacity >= remaining:
                return t + remaining / bw
            remaining -= capacity
            t = end
        raise RuntimeError("transfer did not finish; check the trace")

    def bytes_between(self, start_s: float, end_s: float, rate_cap_bps=None) -> float:
        """Bytes a transfer starting at start_s has delivered by end_s."""
        bits = 0.0
        t = start_s
        while t < end_s:
            bw, end = self._step(t, rate_cap_bps)
            stop = min(end, end_s)
            bits += bw * (stop - t)
            t = stop
        return bits / 8
