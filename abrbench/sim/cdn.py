"""Server-side (CDN) model. Algorithms never see this directly; it only shapes
request timing (TTFB and a server-side rate limit).

Hit or miss for each (segment, quality) object is drawn from a seeded hash, so
every algorithm in a comparison sees the same cache state for the same object;
an object fetched once stays cached for the rest of the session.
"""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class CdnResponse:
    server_delay_s: float  # added to TTFB (origin fetch on a miss, retries, timeouts)
    rate_cap_bps: float | None  # server-side egress limit, None = unlimited
    hit: bool
    new_connection: bool = False  # e.g. failover to another node
    chunked: bool = True  # False: the edge buffers a whole segment before sending it


class CdnModel(ABC):
    name: str = "cdn"

    def reset(self, seed: int) -> None:
        """Prepare for a new session."""

    @abstractmethod
    def respond(self, segment_index: int, quality: int, now_s: float,
                age_s: float | None = None, video: int = 0) -> CdnResponse:
        """age_s: live only, seconds since the segment became available at the origin."""


class AllHitCdn(CdnModel):
    name = "all_hit"

    def respond(self, segment_index, quality, now_s, age_s=None, video=0) -> CdnResponse:
        return CdnResponse(server_delay_s=0.0, rate_cap_bps=None, hit=True)


@dataclass
class ParametricCdn(CdnModel):
    """A parameterised edge cache.

    hit_prob: one probability, or one per quality level (low to high).
    warmup_s: the hit probability ramps up from cold_hit_prob over this time.
    shield_hit_prob: share of edge misses served by a mid-tier shield
        (shield_delay_s) instead of the origin (miss_delay_s, miss_rate_cap_bps).
    overload: (start_s, duration_s, rate_cap_bps, extra_delay_s) for an
        overloaded edge node.
    failure: (start_s, duration_s): requests in the window time out
        (timeout_s), then fail over to another node on a new connection whose
        cache is cold (failover_hit_prob) for the rest of the session.
    error_prob: share of requests answered with a 5xx and retried after
        retry_delay_s.
    live_edge_miss_s: live only; a segment requested within this many seconds
        of becoming available is not yet at the edge (a miss).
    chunked: whether the edge forwards chunks as they arrive (low-latency live).
    """

    name: str = "parametric"
    hit_prob: float | tuple[float, ...] = 1.0
    cold_hit_prob: float | None = None
    warmup_s: float = 0.0
    miss_delay_s: float = 0.15
    miss_rate_cap_bps: float | None = None
    shield_hit_prob: float = 0.0
    shield_delay_s: float = 0.03
    overload: tuple[float, float, float, float] | None = None
    failure: tuple[float, float] | None = None
    timeout_s: float = 1.0
    failover_hit_prob: float = 0.3
    error_prob: float = 0.0
    retry_delay_s: float = 0.5
    live_edge_miss_s: float = 0.0
    chunked: bool = True

    def __post_init__(self) -> None:
        self.reset(0)

    def reset(self, seed: int) -> None:
        self.seed = seed
        self.cached: set[tuple[int, int, int]] = set()
        self.failed_over = False

    def _draw(self, *key) -> float:
        return random.Random("/".join(map(str, (self.name, self.seed) + key))).random()

    def _hit_prob(self, quality: int, now_s: float) -> float:
        if self.failed_over:
            return self.failover_hit_prob
        p = self.hit_prob[min(quality, len(self.hit_prob) - 1)] if isinstance(self.hit_prob, tuple) else self.hit_prob
        if self.cold_hit_prob is not None and self.warmup_s > 0 and now_s < self.warmup_s:
            p = self.cold_hit_prob + (p - self.cold_hit_prob) * now_s / self.warmup_s
        return p

    def respond(self, segment_index, quality, now_s, age_s=None, video=0) -> CdnResponse:
        key = (video, segment_index, quality)
        delay = 0.0
        cap = None
        new_conn = False

        if self.failure is not None:
            start, dur = self.failure
            if start <= now_s < start + dur and not self.failed_over:
                delay += self.timeout_s
                self.failed_over = True
                new_conn = True
                self.cached.clear()

        if self.error_prob > 0 and self._draw("err", *key, round(now_s, 3)) < self.error_prob:
            delay += self.retry_delay_s

        if self.overload is not None:
            start, dur, ocap, extra = self.overload
            if start <= now_s < start + dur:
                cap = ocap
                delay += extra

        hit = key in self.cached
        if not hit:
            edge_miss_live = age_s is not None and age_s < self.live_edge_miss_s
            hit = not edge_miss_live and self._draw("hit", *key, int(self.failed_over)) < self._hit_prob(quality, now_s)
        if not hit:
            if self.shield_hit_prob > 0 and self._draw("shield", *key) < self.shield_hit_prob:
                delay += self.shield_delay_s
            else:
                delay += self.miss_delay_s
                if self.miss_rate_cap_bps is not None:
                    cap = self.miss_rate_cap_bps if cap is None else min(cap, self.miss_rate_cap_bps)
        self.cached.add(key)
        return CdnResponse(server_delay_s=delay, rate_cap_bps=cap, hit=hit, new_connection=new_conn,
                           chunked=self.chunked)
