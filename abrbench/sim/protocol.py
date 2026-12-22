"""Transport protocol model (chunk-level approximation).

What differs between protocols at this level:

* Connection setup before a request: TCP + TLS 1.3 takes 2 RTTs (TLS 1.2: 3);
  QUIC (HTTP/3) takes 1 RTT, and 0 RTTs when resuming a session it has used
  before (0-RTT).
* Connection reuse: keep-alive reuses one connection; without it every request
  pays the handshake.
* Handover: a network change breaks a TCP connection, so the next request (and
  an interrupted transfer) needs a new handshake. QUIC migrates the
  connection and only revalidates the path (about 1 RTT).
* Loss: congestion control turns packet loss into a throughput cap. Cubic uses
  the Mathis et al. formula, MSS / RTT x 1.22 / sqrt(p); BBR is modelled as
  insensitive to random loss (cap = bandwidth x (1 - p)). Reordering is
  counted as 0.1 x its rate of extra loss (modern stacks with RACK tolerate
  most reordering). These are coarse; the packet-level layer is meant to
  check them.
* Bufferbloat: Cubic fills the bottleneck queue, so requests see the full
  queueing delay; BBR keeps the queue short (modelled as 25% of it).
* UDP blocked: HTTP/3 races a TCP connection and falls back after a delay.

HTTP/2 over one TCP connection behaves like HTTP/1.1 keep-alive here: the
simulator makes one request at a time, so multiplexing and its head-of-line
blocking never come into play.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MSS_BYTES = 1460


@dataclass
class ProtocolModel:
    name: str = "http/1.1"
    handshake_rtts: float = 2.0  # new connection
    resume_rtts: float | None = None  # reconnection to a known server (QUIC 0-RTT); None = handshake_rtts
    keep_alive: bool = True
    migrates: bool = False  # survives a handover (QUIC connection migration)
    congestion_control: str = "cubic"  # "cubic" | "bbr"
    first_connect_penalty_s: float = 0.0  # e.g. HTTP/3 falling back to TCP when UDP is blocked

    def __post_init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.connected = False
        self.ever_connected = False
        self.last_activity_s = 0.0
        self.connections = 0
        self.broken_by_handover = 0

    def setup_delay_s(self, now_s: float, rtt_s: float, network=None) -> float:
        """Extra time before a request can be sent (handshakes etc.)."""
        if self.connected and network is not None and not self.migrates:
            if network.handovers_between(self.last_activity_s, now_s):
                self.connected = False
                self.broken_by_handover += 1
        delay = 0.0
        if not (self.connected and self.keep_alive):
            rtts = self.handshake_rtts
            if self.ever_connected and self.resume_rtts is not None:
                rtts = self.resume_rtts
            delay = rtts * rtt_s
            if not self.ever_connected:
                delay += self.first_connect_penalty_s
            self.connected = True
            self.ever_connected = True
            self.connections += 1
        self.last_activity_s = now_s
        return delay

    def touch(self, now_s: float) -> None:
        self.last_activity_s = now_s

    def handover_penalty_s(self, rtt_s: float) -> float:
        """Delay to resume a transfer interrupted by a handover, after the outage."""
        if self.migrates:
            return rtt_s  # path validation
        self.connections += 1
        self.broken_by_handover += 1
        return self.handshake_rtts * rtt_s + rtt_s  # reconnect, then re-request

    def queue_share(self) -> float:
        return 1.0 if self.congestion_control == "cubic" else 0.25

    def rate_cap_bps(self, rtt_s: float, loss: float, reorder: float, bandwidth_bps: float) -> float | None:
        p = loss + 0.1 * reorder
        if p <= 0:
            return None
        if self.congestion_control == "bbr":
            return bandwidth_bps * max(0.0, 1.0 - p) if bandwidth_bps > 0 else None
        return MSS_BYTES * 8 / max(rtt_s, 1e-3) * 1.22 / math.sqrt(p)


def Http11KeepAlive(handshake_rtts: int = 2) -> ProtocolModel:
    """HTTP/1.1, one persistent TCP + TLS 1.3 connection, Cubic (the default)."""
    return ProtocolModel(name="http/1.1", handshake_rtts=handshake_rtts)


PROTOCOLS = {
    "http/1.1": lambda: ProtocolModel(name="http/1.1"),
    "http/1.1-no-keepalive": lambda: ProtocolModel(name="http/1.1-no-keepalive", keep_alive=False),
    "http/1.1-tls1.2": lambda: ProtocolModel(name="http/1.1-tls1.2", handshake_rtts=3.0),
    "http/1.1-bbr": lambda: ProtocolModel(name="http/1.1-bbr", congestion_control="bbr"),
    "http/3": lambda: ProtocolModel(name="http/3", handshake_rtts=1.0, resume_rtts=0.0, migrates=True),
    "http/3-bbr": lambda: ProtocolModel(name="http/3-bbr", handshake_rtts=1.0, resume_rtts=0.0,
                                        migrates=True, congestion_control="bbr"),
    "http/3-udp-blocked": lambda: ProtocolModel(name="http/3-udp-blocked", first_connect_penalty_s=0.3),
}
