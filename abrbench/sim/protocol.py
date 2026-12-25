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
* Transfer speed (loss, reordering, slow start, outages, competing traffic,
  queueing delay) comes from the transport model in transport.py: TCP or
  QUIC, with Cubic or BBR. Its parameters were fitted to the packet-level
  sessions (simulator 0.3.0); the 0.2.0 formulas remain as its LEGACY set.
* UDP blocked: HTTP/3 races a TCP connection and falls back after a delay.

Low-latency delivery as LL-HLS partial segments (`parts`): instead of one
request per segment whose response streams chunks as the encoder makes them
(CMAF chunked transfer, the default), every part is a request of its own,
held by the server until the part exists (a blocking preload hint). Over
HTTP/1.1 the next part is requested when the previous one has arrived, so a
part already available costs a request round trip; with HTTP/2 multiplexing
(`multiplex`) the next part is requested as soon as the previous one starts
arriving, which hides that round trip when a part takes longer than one RTT
to transfer. Outside partial segments HTTP/2 behaves like HTTP/1.1
keep-alive: the player fetches one segment at a time (no separate audio), so
multiplexing and its head-of-line blocking have nothing to act on.
"""

from __future__ import annotations

from dataclasses import dataclass

from abrbench.sim.transport import TransportFit, fit_for


@dataclass
class ProtocolModel:
    name: str = "http/1.1"
    handshake_rtts: float = 2.0  # new connection
    resume_rtts: float | None = None  # reconnection to a known server (QUIC 0-RTT); None = handshake_rtts
    keep_alive: bool = True
    migrates: bool = False  # survives a handover (QUIC connection migration)
    congestion_control: str = "cubic"  # "cubic" | "bbr"
    first_connect_penalty_s: float = 0.0  # e.g. HTTP/3 falling back to TCP when UDP is blocked
    quic: bool = False  # QUIC transport (else TCP)
    parts: bool = False  # low-latency: LL-HLS partial segments instead of chunked transfer
    multiplex: bool = False  # HTTP/2: the next part's request overlaps the current transfer

    def __post_init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.connected = False
        self.ever_connected = False
        self.last_activity_s = 0.0
        self.connections = 0
        self.broken_by_handover = 0
        self.fresh = False  # the last request opened a new connection

    def setup_delay_s(self, now_s: float, rtt_s: float, network=None) -> float:
        """Extra time before a request can be sent (handshakes etc.)."""
        if self.connected and network is not None and not self.migrates:
            if network.handovers_between(self.last_activity_s, now_s):
                self.connected = False
                self.broken_by_handover += 1
        delay = 0.0
        self.fresh = False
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
            self.fresh = True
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

    @property
    def transport(self) -> str:
        return f"{'quic' if self.quic else 'tcp'}-{self.congestion_control}"

    def fit(self) -> TransportFit:
        return fit_for(self.transport)

    def queue_seen(self) -> float:
        """Share of a deep bottleneck queue's delay a request waits behind."""
        return self.fit().queue_seen_deep


def Http11KeepAlive(handshake_rtts: int = 2) -> ProtocolModel:
    """HTTP/1.1, one persistent TCP + TLS 1.3 connection, Cubic (the default)."""
    return ProtocolModel(name="http/1.1", handshake_rtts=handshake_rtts)


PROTOCOLS = {
    "http/1.1": lambda: ProtocolModel(name="http/1.1"),
    "http/1.1-no-keepalive": lambda: ProtocolModel(name="http/1.1-no-keepalive", keep_alive=False),
    "http/1.1-tls1.2": lambda: ProtocolModel(name="http/1.1-tls1.2", handshake_rtts=3.0),
    "http/1.1-bbr": lambda: ProtocolModel(name="http/1.1-bbr", congestion_control="bbr"),
    "http/3": lambda: ProtocolModel(name="http/3", handshake_rtts=1.0, resume_rtts=0.0, migrates=True, quic=True),
    "http/3-bbr": lambda: ProtocolModel(name="http/3-bbr", handshake_rtts=1.0, resume_rtts=0.0,
                                        migrates=True, congestion_control="bbr", quic=True),
    "http/3-udp-blocked": lambda: ProtocolModel(name="http/3-udp-blocked", first_connect_penalty_s=0.3),
    # Low-latency live only: LL-HLS partial segments.
    "ll-hls-parts-http/1.1": lambda: ProtocolModel(name="ll-hls-parts-http/1.1", parts=True),
    "ll-hls-parts-http/2": lambda: ProtocolModel(name="ll-hls-parts-http/2", parts=True, multiplex=True),
}
LL_ONLY = ("ll-hls-parts-http/1.1", "ll-hls-parts-http/2")
