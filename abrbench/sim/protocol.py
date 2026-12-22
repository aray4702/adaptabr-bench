"""Transport protocol model (chunk-level approximation). The MVP default is
HTTP/1.1 over one persistent TCP + TLS 1.3 connection: two RTTs of setup
before the first request, none after."""

from __future__ import annotations

from abc import ABC, abstractmethod


class ProtocolModel(ABC):
    name: str = "protocol"

    def reset(self) -> None:
        """Prepare for a new session (no open connections)."""

    @abstractmethod
    def setup_delay_s(self, now_s: float, rtt_s: float) -> float:
        """Extra time before a request can be sent (handshakes etc.)."""


class Http11KeepAlive(ProtocolModel):
    name = "http/1.1"

    def __init__(self, handshake_rtts: int = 2) -> None:  # TCP (1) + TLS 1.3 (1)
        self.handshake_rtts = handshake_rtts
        self._connected = False

    def reset(self) -> None:
        self._connected = False

    def setup_delay_s(self, now_s: float, rtt_s: float) -> float:
        if self._connected:
            return 0.0
        self._connected = True
        return self.handshake_rtts * rtt_s
