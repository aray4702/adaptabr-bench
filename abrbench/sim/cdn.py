"""Server-side (CDN) model. Algorithms never see this directly; it only shapes
request timing. The MVP uses AllHitCdn; miss/tier/failover models plug in here."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class CdnResponse:
    server_delay_s: float  # added to TTFB (e.g. origin fetch on a miss)
    rate_cap_bps: float | None  # server-side egress limit, None = unlimited
    hit: bool


class CdnModel(ABC):
    name: str = "cdn"

    def reset(self, seed: int) -> None:
        """Prepare for a new session."""

    @abstractmethod
    def respond(self, segment_index: int, quality: int, now_s: float) -> CdnResponse: ...


class AllHitCdn(CdnModel):
    name = "all_hit"

    def respond(self, segment_index: int, quality: int, now_s: float) -> CdnResponse:
        return CdnResponse(server_delay_s=0.0, rate_cap_bps=None, hit=True)
