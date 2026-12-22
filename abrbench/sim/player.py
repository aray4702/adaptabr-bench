"""Chunk-level VOD player loop.

One decision per segment, made when the player is ready to request it (after
waiting if the buffer is full), matching when real players call their ABR
logic. Playback drains the buffer during downloads and waits; an empty buffer
after startup is a stall (rebuffer).

Not modelled yet: user events (seek, pause, swipe), live modes, request abort,
parallel audio/video requests.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.sim.cdn import AllHitCdn, CdnModel
from abrbench.sim.network import NetworkModel
from abrbench.sim.protocol import Http11KeepAlive, ProtocolModel
from abrbench.sim.video import VideoManifest
from abrbench.types import Observation, PlaybackMode, RequestRecord


@dataclass(frozen=True)
class PlayerConfig:
    startup_buffer_s: float = 4.0  # playback starts once this much is buffered
    max_buffer_s: float = 60.0
    history_len: int = 20
    lookahead_segments: int = 5  # how many future segment sizes the player knows


@dataclass(frozen=True)
class SegmentLog:
    index: int
    quality: int
    bitrate_bps: int
    request_time_s: float
    ttfb_s: float
    transfer_time_s: float
    wait_before_s: float  # idle time because the buffer was full
    buffer_before_s: float
    buffer_after_s: float
    stall_s: float  # rebuffering caused while this segment downloaded
    cdn_hit: bool


@dataclass
class SessionLog:
    algorithm: str
    trace: str
    video: str
    seed: int
    bitrates_bps: tuple[int, ...] = ()  # the video's ladder, ascending
    segments: list[SegmentLog] = field(default_factory=list)
    startup_delay_s: float | None = None
    stalls: list[tuple[float, float]] = field(default_factory=list)  # (start, duration)
    end_time_s: float = 0.0


def run_vod_session(
    algorithm: ABRAlgorithm,
    video: VideoManifest,
    network: NetworkModel,
    cdn: CdnModel | None = None,
    protocol: ProtocolModel | None = None,
    config: PlayerConfig = PlayerConfig(),
    seed: int = 0,
) -> SessionLog:
    cdn = cdn or AllHitCdn()
    protocol = protocol or Http11KeepAlive()
    algorithm.reset()
    cdn.reset(seed)
    protocol.reset()

    log = SessionLog(
        algorithm=algorithm.label, trace=network.trace.name, video=video.name, seed=seed,
        bitrates_bps=tuple(video.bitrates_bps),
    )
    dur = video.segment_duration_s
    n = video.num_segments
    t = 0.0
    buffer = 0.0
    playing = False
    last_quality: int | None = None
    history: deque[RequestRecord] = deque(maxlen=config.history_len)

    for i in range(n):
        wait = 0.0
        if playing and buffer + dur > config.max_buffer_s:
            wait = buffer + dur - config.max_buffer_s
            t += wait
            buffer -= wait

        obs = Observation(
            now_s=t,
            mode=PlaybackMode.VOD,
            buffer_s=buffer,
            last_quality=last_quality,
            segment_index=i,
            segments_remaining=n - i,
            segment_duration_s=dur,
            bitrates_bps=video.bitrates_bps,
            upcoming_sizes=video.segment_sizes[i : i + config.lookahead_segments],
            history=tuple(history),
            protocol=protocol.name,
        )
        quality = algorithm.decide(obs).quality
        size = video.segment_sizes[i][quality]

        request_time = t
        response = cdn.respond(i, quality, t)
        ttfb = protocol.setup_delay_s(t, network.rtt_s) + network.rtt_s + response.server_delay_s
        first_byte = t + ttfb
        end = network.transfer_end(first_byte, size, response.rate_cap_bps)
        elapsed = end - request_time

        buffer_before = buffer
        stall = 0.0
        if playing:
            if elapsed > buffer:
                stall = elapsed - buffer
                log.stalls.append((request_time + buffer, stall))
                buffer = 0.0
            else:
                buffer -= elapsed
        t = end
        buffer += dur
        if not playing and buffer >= config.startup_buffer_s:
            playing = True
            log.startup_delay_s = t

        history.append(
            RequestRecord(
                segment_index=i,
                quality=quality,
                size_bytes=size,
                request_time_s=request_time,
                ttfb_s=ttfb,
                transfer_time_s=end - first_byte,
            )
        )
        log.segments.append(
            SegmentLog(
                index=i,
                quality=quality,
                bitrate_bps=video.bitrates_bps[quality],
                request_time_s=request_time,
                ttfb_s=ttfb,
                transfer_time_s=end - first_byte,
                wait_before_s=wait,
                buffer_before_s=buffer_before,
                buffer_after_s=buffer,
                stall_s=stall,
                cdn_hit=response.hit,
            )
        )
        last_quality = quality

    if log.startup_delay_s is None:  # video shorter than the startup threshold
        log.startup_delay_s = t
    log.end_time_s = t + buffer  # remaining buffer plays out
    return log
