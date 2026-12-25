"""The shared interface between the simulator and every ABR algorithm.

An algorithm sees only an ``Observation`` (signals a real player can observe on
the client) and returns a ``Decision``. Nothing server-side is exposed: CDN
cache state, for example, is visible only indirectly through request timing.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PlaybackMode(str, Enum):
    VOD = "vod"
    LIVE = "live"
    LL_LIVE = "ll_live"


class UserEventType(str, Enum):
    SEEK = "seek"
    PAUSE = "pause"
    RESUME = "resume"
    SWIPE_AWAY = "swipe_away"  # VOD short video: move to the next video
    CHANNEL_SWITCH = "channel_switch"  # live: join another channel at its live edge
    MANUAL_QUALITY = "manual_quality"


@dataclass(frozen=True)
class UserEvent:
    time_s: float
    type: UserEventType
    value: float | int | None = None


@dataclass(frozen=True)
class RequestRecord:
    """One completed segment download, as the client measured it."""

    segment_index: int
    quality: int
    size_bytes: int
    request_time_s: float
    ttfb_s: float  # request sent -> first byte (connection setup + RTT + server time)
    transfer_time_s: float  # first byte -> last byte
    # Time bytes were actually flowing. Equals transfer_time_s for whole-segment
    # delivery; smaller with chunked (low-latency) delivery, where the transfer
    # idles while the encoder produces the next chunk. A chunk-aware estimator
    # (e.g. one that times each chunk) can measure roughly this.
    active_transfer_time_s: float | None = None
    # Number of separate requests the segment was fetched in: >1 for LL-HLS
    # partial segments, where a player can time each part on its own.
    parts: int = 1

    @property
    def total_time_s(self) -> float:
        return self.ttfb_s + self.transfer_time_s

    @property
    def transfer_throughput_bps(self) -> float:
        return self.size_bytes * 8 / max(self.transfer_time_s, 1e-9)

    @property
    def active_throughput_bps(self) -> float:
        t = self.active_transfer_time_s if self.active_transfer_time_s is not None else self.transfer_time_s
        return self.size_bytes * 8 / max(t, 1e-9)

    @property
    def total_throughput_bps(self) -> float:
        """Classic "segment size / total download time" estimate."""
        return self.size_bytes * 8 / max(self.total_time_s, 1e-9)


@dataclass(frozen=True)
class Observation:
    """Everything an algorithm may use for one decision."""

    now_s: float
    mode: PlaybackMode
    buffer_s: float
    last_quality: int | None
    segment_index: int  # index of the segment about to be requested
    segments_remaining: int | None  # including this one; None for live
    segment_duration_s: float
    bitrates_bps: tuple[int, ...]  # ascending
    # upcoming_sizes[k][q]: size in bytes of segment (segment_index + k) at quality q.
    # May be empty when sizes are unknown (e.g. live); algorithms then estimate
    # from bitrate * segment duration.
    upcoming_sizes: tuple[tuple[int, ...], ...]
    history: tuple[RequestRecord, ...]  # most recent last
    user_events: tuple[UserEvent, ...] = ()  # events since the previous decision
    protocol: str = "http/1.1"
    # Live and low-latency live only.
    live_latency_s: float | None = None
    target_latency_s: float | None = None
    playback_rate: float = 1.0

    def segment_size(self, ahead: int, quality: int) -> float:
        """Known size of a future segment, or an estimate from its bitrate."""
        if ahead < len(self.upcoming_sizes):
            return self.upcoming_sizes[ahead][quality]
        return self.bitrates_bps[quality] * self.segment_duration_s / 8


@dataclass(frozen=True)
class Decision:
    quality: int
    playback_rate: float = 1.0  # used by low-latency live; VOD ignores it


@dataclass(frozen=True)
class DownloadProgress:
    """A download in progress, as a player's progress events report it.

    Algorithms that set ``progress_interval_s`` get one of these every that
    many seconds while a whole segment downloads, and may answer with a
    quality to cancel the request and fetch the same segment at instead
    (request abandonment). Low-latency chunked transfers are not checked.
    """

    now_s: float
    segment_index: int
    quality: int
    request_time_s: float
    first_byte_s: float | None  # None until the first byte arrives
    bytes_loaded: float
    bytes_total: int
    segment_sizes: tuple[int, ...]  # this segment at every quality
    segment_duration_s: float
    buffer_s: float
    started: bool  # playback has started (a stall since then still counts as started)
    paused: bool  # paused by the user
    playback_rate: float
    bitrates_bps: tuple[int, ...]
    history: tuple[RequestRecord, ...]  # completed downloads, most recent last
    live: bool = False

    @property
    def elapsed_s(self) -> float:
        return self.now_s - self.request_time_s
