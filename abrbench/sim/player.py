"""Chunk-level player engine: VOD, live and low-latency live, with user events.

One ABR decision per segment, made when the player is ready to request it
(after waiting for buffer room and, in live, for the segment to exist), which
is when real players call their ABR logic.

Time and playback
* Playback drains the buffer at the playback rate while playing; it stops
  while the user has paused, before the first frame (startup) and during a
  stall. An empty buffer while playing is a stall; playback resumes once the
  buffer holds `resume_buffer_s` (one segment, or one chunk in low-latency
  live).
* VOD: every segment exists from the start. Live: segment i of a channel is
  produced during content time [i*d, (i+1)*d) and is available at the origin
  `encoder_delay_s` after that. Latency is wall-clock time minus the content
  time being shown.
* Low-latency live: segments are delivered in chunks as the encoder produces
  them (CMAF chunked transfer), so a request is sent when a segment starts
  being produced, and the transfer idles between chunks. The player's
  catch-up controller adjusts the playback rate toward the target latency,
  and jumps to the live edge if latency exceeds `max_latency_s`.

User events (see types.UserEventType)
* PAUSE (value = seconds): playback stops, downloads continue.
* SEEK: VOD value = new content position (s); live value = seconds behind the
  live edge (within the DVR window). The buffer is flushed, an in-flight
  download is aborted, and the time until playback resumes is the seek
  latency.
* SWIPE_AWAY (VOD playlist) / CHANNEL_SWITCH (live): flush and start the
  next video or channel; its startup delay is recorded as a join.

Not modelled: separate audio/video downloads, request abandonment by the ABR
logic, manifest/playlist requests.
"""

from __future__ import annotations

import dataclasses
import math
import random
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.sim.cdn import AllHitCdn, CdnModel
from abrbench.sim.network import NetworkModel
from abrbench.sim.protocol import Http11KeepAlive, ProtocolModel
from abrbench.sim.transport import TransferCaps
from abrbench.sim.video import VideoManifest, synthetic_vod
from abrbench.types import DownloadProgress, Observation, PlaybackMode, RequestRecord, UserEvent, UserEventType


@dataclass(frozen=True)
class PlayerConfig:
    startup_buffer_s: float = 4.0  # playback starts once this much is buffered
    max_buffer_s: float = 60.0
    history_len: int = 20
    lookahead_segments: int = 5  # how many future segment sizes the player knows (VOD)
    resume_buffer_s: float | None = None  # None: one segment (one chunk in LL)
    target_latency_s: float = 12.0  # live
    max_latency_s: float | None = None  # live: jump to the live edge beyond this
    catchup: bool = False  # live: adjust playback rate toward the target latency
    catchup_max_delta: float = 0.1  # rate stays within 1 +/- this
    catchup_min_buffer_s: float = 0.5  # never speed up with less buffer than this
    session_s: float | None = None  # stop after this much wall time (live, short video)
    latency_sample_s: float = 0.25
    # Optional buffer cap that depends on the bitrate being fetched (hls.js:
    # max(60 MB / level bitrate, 30 s), at most 600 s). Gets the last chosen
    # quality's bitrate in bit/s; replaces max_buffer_s when set.
    max_buffer_fn: Callable[[float], float] | None = None


def default_config(mode: PlaybackMode, segment_duration_s: float = 4.0, **overrides) -> PlayerConfig:
    """Player defaults per mode. Live: 3 segments behind the edge (about what
    HLS players aim for). Low-latency live: 3 s target, start at 0.5 s of
    buffer, catch-up on. These are bench choices, not one player's settings."""
    if mode == PlaybackMode.VOD:
        base = PlayerConfig()
    elif mode == PlaybackMode.LIVE:
        base = PlayerConfig(target_latency_s=3 * segment_duration_s, session_s=180.0)
    else:
        base = PlayerConfig(startup_buffer_s=0.5, max_buffer_s=8.0, resume_buffer_s=0.5,
                            target_latency_s=3.0, max_latency_s=7.0, catchup=True, session_s=180.0)
    return dataclasses.replace(base, **overrides)


@dataclass(frozen=True)
class Content:
    mode: PlaybackMode
    videos: tuple[VideoManifest, ...]  # VOD: playlist (swipe moves on); live: channels
    chunks_per_segment: int = 1  # >1: chunked delivery (low-latency live)
    encoder_delay_s: float = 0.0  # live: capture -> available at the origin
    dvr_window_s: float = 120.0  # live: how far behind the edge a viewer can seek
    name: str = ""


def vod_content(video: VideoManifest) -> Content:
    return Content(PlaybackMode.VOD, (video,), name=video.name)


def live_content(mode: PlaybackMode, seed: int = 0, segment_duration_s: float | None = None,
                 session_s: float = 180.0, channels: int = 1, dvr_window_s: float = 120.0) -> Content:
    """Synthetic live channels. Live: 4 s segments, 1 s encoder delay.
    Low-latency live: 2 s segments in 4 chunks of 0.5 s, 0.5 s encoder delay."""
    ll = mode == PlaybackMode.LL_LIVE
    d = segment_duration_s or (2.0 if ll else 4.0)
    n = int((dvr_window_s + session_s) / d) + 40
    vids = tuple(synthetic_vod(segment_duration_s=d, num_segments=n, seed=seed * 101 + k) for k in range(channels))
    return Content(mode, vids, chunks_per_segment=4 if ll else 1, encoder_delay_s=0.5 if ll else 1.0,
                   dvr_window_s=dvr_window_s, name=f"{mode.value}_s{seed}")


@dataclass(frozen=True)
class SegmentLog:
    index: int
    quality: int
    bitrate_bps: int
    request_time_s: float
    ttfb_s: float
    transfer_time_s: float
    wait_before_s: float  # idle time: buffer full, or waiting for a live segment
    buffer_before_s: float
    buffer_after_s: float
    stall_s: float  # rebuffering while this segment downloaded
    cdn_hit: bool
    video: int = 0
    aborted: bool = False
    size_bytes: int = 0
    abandoned: bool = False  # cancelled by the algorithm (request abandonment), then re-requested


@dataclass
class SessionLog:
    algorithm: str
    trace: str
    video: str
    seed: int
    bitrates_bps: tuple[int, ...] = ()  # the ladder, ascending
    mode: PlaybackMode = PlaybackMode.VOD
    segments: list[SegmentLog] = field(default_factory=list)
    startup_delay_s: float | None = None  # first join
    stalls: list[tuple[float, float]] = field(default_factory=list)  # (start, duration)
    end_time_s: float = 0.0
    joins: list[float] = field(default_factory=list)  # startup delay of every video/channel join
    seeks: list[float] = field(default_factory=list)  # seek latencies
    latency_samples: list[float] = field(default_factory=list)  # live, every latency_sample_s
    target_latency_s: float | None = None
    rate_change_time_s: float = 0.0  # time played at a rate other than 1
    rate_dev_integral: float = 0.0  # integral of |rate - 1| over playing time
    playing_time_s: float = 0.0
    live_edge_jumps: int = 0
    aborted_bytes: float = 0.0
    total_bytes: float = 0.0
    abandonments: int = 0
    connections: int = 0
    handover_breaks: int = 0


class _Engine:
    def __init__(self, algorithm, content, network, cdn, protocol, config, events, seed):
        self.algo = algorithm
        self.content = content
        self.net = network
        self.cdn = cdn
        self.proto = protocol
        self.cfg = config
        self.mode = content.mode
        self.live = self.mode != PlaybackMode.VOD
        self.rng = random.Random(f"engine/{seed}")
        self.events = sorted(events, key=lambda e: e.time_s)
        self.ev_i = 0
        self.events_since_decision: list[UserEvent] = []

        v0 = content.videos[0]
        self.log = SessionLog(algorithm=algorithm.label, trace=network.name, video=content.name or v0.name,
                              seed=seed, bitrates_bps=tuple(v0.bitrates_bps), mode=self.mode,
                              target_latency_s=config.target_latency_s if self.live else None)
        self.t = 0.0
        self.link_busy_until = 0.0  # end of the last chunk on the link (TBF_BURST_BYTES)
        self.buffer = 0.0
        self.pos = 0.0
        self.started = False
        self.ever_started = False
        self.stalled = False
        self.stall_start = 0.0
        self.paused_until = -1.0
        self.ended = False  # VOD: current video played to its end
        self.finished = False
        self.rate = 1.0
        self.video = 0
        self.seg = 0
        self.join_time = 0.0
        self.join_kind = "join"
        self.next_sample = 0.0
        self.history: deque[RequestRecord] = deque(maxlen=config.history_len)
        self.last_quality: int | None = None
        # Live clock: channel k's segment i is produced during content time
        # [i*d, (i+1)*d); content time c is captured at wall time c - J_k.
        d = v0.segment_duration_s
        edge = int(content.dvr_window_s / d)
        self.channel_J = [(edge + 1) * d + content.encoder_delay_s + self.rng.uniform(0, d)
                          for _ in content.videos]
        self.J = self.channel_J[0]
        if self.live:
            self._join_live(0)

    # ---- helpers ---------------------------------------------------------
    @property
    def video_m(self) -> VideoManifest:
        return self.content.videos[self.video]

    @property
    def dur(self) -> float:
        return self.video_m.segment_duration_s

    def latency(self, t: float | None = None, pos: float | None = None) -> float:
        return (self.t if t is None else t) + self.J - (self.pos if pos is None else pos)

    def seg_available(self, i: int) -> float:
        return (i + 1) * self.dur + self.content.encoder_delay_s - self.J

    def seg_production_start(self, i: int) -> float:
        return i * self.dur + self.content.encoder_delay_s - self.J

    def chunk_available(self, i: int, j: int, c: int) -> float:
        return i * self.dur + (j + 1) * self.dur / c + self.content.encoder_delay_s - self.J

    def resume_threshold(self) -> float:
        if self.cfg.resume_buffer_s is not None:
            return self.cfg.resume_buffer_s
        return self.dur / max(1, self.content.chunks_per_segment)

    def stall_time(self) -> float:
        total = sum(s for _, s in self.log.stalls)
        if self.stalled:
            total += self.t - self.stall_start
        return total

    def _close_stall(self) -> None:
        if self.stalled:
            self.log.stalls.append((self.stall_start, self.t - self.stall_start))
            self.stalled = False

    def _join_live(self, channel: int) -> None:
        self.video = channel
        self.J = self.channel_J[channel]
        start = self.t + self.J - self.cfg.target_latency_s
        self.seg = max(0, int(start // self.dur))
        self.pos = self.seg * self.dur

    def _flush(self, kind: str) -> None:
        self._close_stall()
        self.buffer = 0.0
        self.started = False
        self.ended = False
        self.join_time = self.t
        self.join_kind = kind

    # ---- playback clock ----------------------------------------------------
    def _playing(self) -> bool:
        return self.started and not self.stalled and not self.ended and self.t >= self.paused_until

    def _move(self, t_new: float, playing: bool) -> None:
        dt = t_new - self.t
        if dt <= 0:
            return
        r = self.rate if playing else 0.0
        if self.live and self.ever_started:
            while self.next_sample <= t_new:
                g = self.next_sample
                if g >= self.t:
                    self.log.latency_samples.append(self.latency(g, self.pos + (g - self.t) * r))
                self.next_sample += self.cfg.latency_sample_s
        if playing:
            self.buffer = max(0.0, self.buffer - dt * r)
            self.pos += dt * r
            self.log.playing_time_s += dt
            if abs(self.rate - 1.0) > 1e-3:
                self.log.rate_change_time_s += dt
                self.log.rate_dev_integral += abs(self.rate - 1.0) * dt
        self.t = t_new

    def advance(self, t1: float) -> bool:
        """Run the clock to t1. Returns True if a user event flushed the buffer
        (the caller must abandon what it was doing)."""
        for _ in range(1_000_000):
            if self.t >= t1 - 1e-12:
                return False
            te = self.events[self.ev_i].time_s if self.ev_i < len(self.events) else math.inf
            if te <= self.t + 1e-12:
                ev = self.events[self.ev_i]
                self.ev_i += 1
                self.events_since_decision.append(ev)
                if self._apply_event(ev):
                    return True
                continue
            t_next = min(t1, te)
            if self.t < self.paused_until:
                t_next = min(t_next, self.paused_until)
            playing = self._playing()
            if playing:
                t_empty = self.t + self.buffer / self.rate
                if t_empty < t_next:
                    self._move(t_empty, True)
                    self.buffer = 0.0
                    if not self.live and self.seg >= self.video_m.num_segments:
                        self.ended = True
                    else:
                        self.stalled = True
                        self.stall_start = self.t
                    continue
            self._move(t_next, playing)
        raise RuntimeError("clock did not advance")

    def _apply_event(self, ev: UserEvent) -> bool:
        kind = ev.type
        if kind == UserEventType.PAUSE:
            self.paused_until = max(self.paused_until, self.t) + float(ev.value or 0.0)
            return False
        if kind == UserEventType.SEEK:
            self._flush("seek")
            if self.live:
                edge = self.t + self.J
                behind = min(float(ev.value or 0.0), self.content.dvr_window_s)
                target = max(edge - behind - self.cfg.target_latency_s, 0.0)
            else:
                last = (self.video_m.num_segments - 1) * self.dur
                target = min(max(float(ev.value or 0.0), 0.0), last)
            self.seg = int(target // self.dur)
            self.pos = self.seg * self.dur
            return True
        if kind in (UserEventType.SWIPE_AWAY, UserEventType.CHANNEL_SWITCH):
            self._flush("join")
            if self.live:
                self._join_live((self.video + 1) % len(self.content.videos))
            else:
                if self.video + 1 >= len(self.content.videos):
                    self.finished = True
                    return True
                self.video += 1
                self.seg = 0
                self.pos = 0.0
            return True
        return False  # MANUAL_QUALITY and RESUME are not simulated

    def _add_media(self, seconds: float) -> None:
        self.buffer += seconds
        if not self.started:
            if self.buffer >= min(self.cfg.startup_buffer_s, self._remaining_media()) - 1e-9:
                self.started = True
                self.ever_started = True
                delay = self.t - self.join_time
                if self.join_kind == "seek":
                    self.log.seeks.append(delay)
                else:
                    self.log.joins.append(delay)
                    if self.log.startup_delay_s is None:
                        self.log.startup_delay_s = delay
                if self.live and self.next_sample < self.t:
                    self.next_sample = self.t
        elif self.stalled and self.buffer >= self.resume_threshold() - 1e-9:
            self._close_stall()

    def _remaining_media(self) -> float:
        if self.live:
            return math.inf
        return self.buffer + (self.video_m.num_segments - self.seg) * self.dur

    def _catchup_rate(self) -> float:
        # dash.js-style default controller: a sigmoid of the latency error,
        # bounded to 1 +/- catchup_max_delta; no speed-up on a thin buffer.
        delta = self.latency() - self.cfg.target_latency_s
        cpr = self.cfg.catchup_max_delta
        rate = 1 - cpr + (2 * cpr) / (1 + math.exp(-5 * delta))
        if rate > 1 and self.buffer < self.cfg.catchup_min_buffer_s:
            rate = 1.0
        return rate

    def _session_over(self) -> bool:
        return self.cfg.session_s is not None and self.t >= self.cfg.session_s

    # ---- main loop ---------------------------------------------------------
    def run(self) -> SessionLog:
        for _ in range(1_000_000):
            if self.finished or self._session_over():
                break
            if not self.live and self.seg >= self.video_m.num_segments:
                if not self._play_out():
                    break
                continue
            if self.live and self.seg >= self.video_m.num_segments:
                break
            wait_start = self.t
            if self._wait_for_room() or self._wait_for_live() or self._check_live_edge():
                continue
            if self.finished or self._session_over():
                break
            self._download(self.t - wait_start)
        self._close_stall()
        if self.log.startup_delay_s is None:
            self.log.startup_delay_s = self.t
        self.log.end_time_s = self.t + (self.buffer / self.rate if not self.live and not self.ended else 0.0)
        self.log.connections = self.proto.connections
        self.log.handover_breaks = self.proto.broken_by_handover
        return self.log

    def _play_out(self) -> bool:
        """VOD: everything downloaded. Play the rest; then wait for the next
        user event (e.g. a swipe) if any. Returns False when the session ends."""
        if not self.started:  # video shorter than the startup threshold
            self._add_media(0.0)
        if not self.ended:
            horizon = self.t + self.buffer / self.rate + max(0.0, self.paused_until - self.t) + 1e-6
            if self.advance(horizon):
                return not self.finished
            return True
        if self.ev_i < len(self.events) and not self._session_over():
            stop = self.events[self.ev_i].time_s
            if self.cfg.session_s is not None:
                stop = min(stop, self.cfg.session_s)
            self.advance(stop + 1e-9)
            return not self.finished
        return False

    def _max_buffer(self) -> float:
        if self.cfg.max_buffer_fn is None:
            return self.cfg.max_buffer_s
        q = self.last_quality if self.last_quality is not None else 0
        return self.cfg.max_buffer_fn(self.video_m.bitrates_bps[q])

    def _wait_for_room(self) -> bool:
        while self.buffer + self.dur > self._max_buffer() + 1e-9:
            if self.t < self.paused_until:
                dt = self.paused_until - self.t
            elif self._playing():
                dt = (self.buffer + self.dur - self._max_buffer()) / self.rate
            else:
                break
            if self.advance(self.t + max(dt, 1e-6)):
                return True
            if self._session_over():
                return False
        return False

    def _chunked(self) -> bool:
        return self.live and self.content.chunks_per_segment > 1

    def _wait_for_live(self) -> bool:
        if not self.live:
            return False
        ready = self.seg_production_start(self.seg) if self._chunked() else self.seg_available(self.seg)
        if self.t < ready:
            return self.advance(ready)
        return False

    def _check_live_edge(self) -> bool:
        if not (self.live and self.cfg.max_latency_s is not None and self.ever_started):
            return False
        if self.latency() <= self.cfg.max_latency_s:
            return False
        # When segments are longer than max_latency - target, a jump can't bring
        # latency under the limit (the join is segment-aligned): jump once, not
        # again at the same moment, which would loop forever.
        if getattr(self, "_last_jump_t", None) == self.t:
            return False
        self._last_jump_t = self.t
        # Jump to the live edge: flush and refill; the gap counts as a stall.
        self.log.live_edge_jumps += 1
        was_started = self.started
        self.buffer = 0.0
        self._join_live(self.video)
        if was_started and not self.stalled:
            self.stalled = True
            self.stall_start = self.t
        return True

    def _observation(self) -> Observation:
        """What the algorithm sees before choosing the next segment."""
        v = self.video_m
        seg, dur = self.seg, self.dur
        lat = self.latency() if self.live else None
        return Observation(
            now_s=self.t,
            mode=self.mode,
            buffer_s=self.buffer,
            last_quality=self.last_quality,
            segment_index=seg,
            segments_remaining=None if self.live else v.num_segments - seg,
            segment_duration_s=dur,
            bitrates_bps=v.bitrates_bps,
            upcoming_sizes=() if self.live else v.segment_sizes[seg: seg + self.cfg.lookahead_segments],
            history=tuple(self.history),
            user_events=tuple(self.events_since_decision),
            protocol=self.proto.name,
            live_latency_s=lat,
            target_latency_s=self.cfg.target_latency_s if self.live else None,
            playback_rate=self.rate,
        )

    def _download(self, waited: float) -> None:
        obs = self._observation()
        self.events_since_decision = []
        decision = self.algo.decide(obs)
        q = decision.quality
        explicit_rate = decision.playback_rate != 1.0 or getattr(self.algo, "controls_rate", False)
        if self.live and explicit_rate:
            self.rate = min(2.0, max(0.5, decision.playback_rate))
        elif self.live and self.cfg.catchup:
            self.rate = self._catchup_rate()
        while True:
            # A request the algorithm abandons is re-requested at the quality
            # it names, without a new decision.
            q = self._fetch(q, waited, explicit_rate)
            if q is None:
                return
            waited = 0.0

    def _fetch(self, q: int, waited: float, explicit_rate: bool) -> int | None:
        """Request segment ``self.seg`` at quality ``q``. Returns a new quality
        if the algorithm abandoned the request, else None."""
        v = self.video_m
        seg, dur = self.seg, self.dur
        size = v.segment_sizes[seg][q]
        t_req = self.t
        buffer_before = self.buffer
        stall_before = self.stall_time()
        net = self.net
        rtt = net.base_rtt_at(t_req) + net.queue_delay_at(t_req) * self.proto.queue_seen()
        if net.jitter_s > 0:
            rtt += self.rng.uniform(0.0, net.jitter_s)
        age = t_req - self.seg_available(seg) if self.live else None
        resp = self.cdn.respond(seg, q, t_req, age_s=age, video=self.video)
        if resp.new_connection:
            self.proto.connected = False
        ttfb = self.proto.setup_delay_s(t_req, rtt, net) + rtt + resp.server_delay_s
        first_byte = t_req + ttfb
        fit = self.proto.fit()
        # The transport's cap follows loss, competing traffic, slow start and
        # outages during the transfer (transport.py).
        cap = TransferCaps(fit, net, first_byte, rtt, self.proto.fresh, resp.rate_cap_bps)

        def partial_log(got: float, abandoned: bool) -> None:
            self.log.aborted_bytes += got
            self.log.total_bytes += got
            self.log.segments.append(SegmentLog(
                index=seg, quality=q, bitrate_bps=v.bitrates_bps[q], request_time_s=t_req, ttfb_s=ttfb,
                transfer_time_s=self.t - first_byte, wait_before_s=waited, buffer_before_s=buffer_before,
                buffer_after_s=self.buffer, stall_s=self.stall_time() - stall_before, cdn_hit=resp.hit,
                video=self.video, aborted=True, size_bytes=int(got), abandoned=abandoned))
            self.proto.touch(self.t)

        chunks = self.content.chunks_per_segment if self._chunked() else 1
        parts = self._chunked() and self.proto.parts
        if self._chunked() and not resp.chunked and not parts:
            chunks = 1  # the edge buffers the whole segment before sending it
            first_byte = max(first_byte, self.seg_available(seg) + rtt / 2)
            ttfb = first_byte - t_req  # the client sees the hold as a long first byte
        chunk_size = size / chunks
        chunk_dur = dur / chunks
        interval = getattr(self.algo, "progress_interval_s", None) if chunks == 1 else None
        owd = rtt * CHUNK_DELAY_RTT if chunks > 1 else 0.0
        if owd and not parts:
            # Bytes of chunk 0 leave the server when it exists and arrive a one-way delay later.
            first_byte = max(first_byte, self.chunk_available(seg, 0, chunks) + owd)
            ttfb = first_byte - t_req
        cur = first_byte
        active = 0.0
        prev_first = first_byte
        retry_first = None  # first byte of the retried request after a handover broke the connection
        for j in range(chunks):
            ready = self.chunk_available(seg, j, chunks) if chunks > 1 else -math.inf
            start = max(cur, ready + owd)
            if parts and j > 0:
                # LL-HLS part j is a request of its own, held until the part
                # exists. HTTP/1.1 sends it once part j-1 has arrived (cur);
                # HTTP/2 as soon as part j-1 starts arriving.
                sent = prev_first if self.proto.multiplex else cur
                start = max(start, sent + rtt)
            meas = max(cur, ready) if CHUNK_TIMING_FROM_PRODUCTION else start
            prev_first = start
            tok = 0.0
            if TBF_BURST_BYTES and chunks > 1:
                # A token-bucket bottleneck saves up to its burst while the link is idle
                # and lets that many bytes through at once when the next chunk arrives.
                idle = max(0.0, start - self.link_busy_until)
                tok = min(TBF_BURST_BYTES, 0.999 * chunk_size, net.bandwidth_at(start) / 8 * idle)
            end = net.transfer_end(start, chunk_size - tok, cap)
            if TLS_RECORD_BYTES and chunks > 1 and not CHUNK_TIMING_FROM_PRODUCTION:
                # Over TLS the player sees a chunk's first bytes only once its whole
                # first record has arrived and been decrypted.
                rec = min(TLS_RECORD_BYTES, chunk_size) - tok
                if rec > 0:
                    meas = min(end, max(meas, net.transfer_end(start, rec, cap)))
            first_start, hand = start, None
            for h, outage in net.handovers_between(start, end):
                if h >= end:
                    continue
                sent = net.bytes_between(start, h, cap)
                resume = h + outage + self.proto.handover_penalty_s(rtt)
                remaining = chunk_size - sent if self.proto.migrates else chunk_size
                hand = (h, resume, sent if self.proto.migrates else 0.0)
                if not self.proto.migrates and chunks == 1:
                    # The request failed with the connection; the player sees the
                    # retry as the response: first byte at `resume`.
                    retry_first = resume
                start = resume
                # A new connection (TCP) or a new path (QUIC): slow start again.
                cap2 = TransferCaps(fit, net, resume, rtt, True, resp.rate_cap_bps)
                end = net.transfer_end(resume, remaining, cap2)
                break
            else:
                cap2 = cap

            def loaded(t: float, j=j, first_start=first_start, hand=hand, cap2=cap2) -> float:
                """Bytes of this request received by time t."""
                done = j * chunk_size
                if t <= first_start:
                    return done
                if hand is None or t < hand[0]:
                    return done + min(chunk_size, net.bytes_between(first_start, t, cap))
                if t < hand[1]:
                    return done + net.bytes_between(first_start, hand[0], cap)
                return done + min(chunk_size, hand[2] + net.bytes_between(hand[1], t, cap2))

            if interval:
                tick = t_req + interval
                while tick < end:
                    if self.advance(tick):
                        partial_log(loaded(self.t), abandoned=False)
                        return None
                    new_q = self.algo.on_progress(DownloadProgress(
                        now_s=self.t, segment_index=seg, quality=q, request_time_s=t_req,
                        first_byte_s=first_byte if self.t >= first_byte else None,
                        bytes_loaded=loaded(self.t), bytes_total=size, segment_sizes=tuple(v.segment_sizes[seg]),
                        segment_duration_s=dur, buffer_s=self.buffer,
                        started=self.started, paused=self.t < self.paused_until,
                        playback_rate=self.rate, bitrates_bps=v.bitrates_bps, history=tuple(self.history),
                        live=self.live))
                    if new_q is not None and new_q != q:
                        self.log.abandonments += 1
                        partial_log(loaded(self.t), abandoned=True)
                        return new_q
                    tick += interval
            active += end - (meas if hand is None else start)
            if self.advance(end):
                partial_log(j * chunk_size + net.bytes_between(start, self.t, cap2), abandoned=False)
                return None
            self._add_media(chunk_dur)
            cur = end
            self.link_busy_until = end
            if self.live and self.cfg.catchup and not explicit_rate and chunks > 1:
                self.rate = self._catchup_rate()

        self.proto.touch(cur)
        self.log.total_bytes += size
        if retry_first is not None:
            first_byte, ttfb = retry_first, retry_first - t_req
        self.history.append(RequestRecord(
            segment_index=seg, quality=q, size_bytes=size, request_time_s=t_req, ttfb_s=ttfb,
            transfer_time_s=cur - first_byte, active_transfer_time_s=active, parts=chunks if parts else 1))
        self.log.segments.append(SegmentLog(
            index=seg, quality=q, bitrate_bps=v.bitrates_bps[q], request_time_s=t_req, ttfb_s=ttfb,
            transfer_time_s=cur - first_byte, wait_before_s=waited, buffer_before_s=buffer_before,
            buffer_after_s=self.buffer, stall_s=self.stall_time() - stall_before, cdn_hit=resp.hit,
            video=self.video, size_bytes=size))
        self.last_quality = q
        self.seg += 1
        return None


# Analysis switches for the low-latency gap study (abrbench/packet/ll_gap.py).
# Off by default: the published results use neither.
CHUNK_DELAY_RTT = 0.0  # each chunk arrives this many RTTs after it exists (0.5 = the one-way delay)
TLS_RECORD_BYTES = 0  # the player sees a chunk start only after its first TLS record (16384 bytes)
TBF_BURST_BYTES = 0  # token-bucket burst at the bottleneck, as in the testbed's tbf (20000 bytes)
CHUNK_TIMING_FROM_PRODUCTION = False  # time chunks from when they exist, as the testbed client does


def run_session(
    algorithm: ABRAlgorithm,
    content: Content,
    network: NetworkModel,
    cdn: CdnModel | None = None,
    protocol: ProtocolModel | None = None,
    config: PlayerConfig | None = None,
    events: list[UserEvent] | tuple[UserEvent, ...] = (),
    seed: int = 0,
) -> SessionLog:
    cdn = cdn or AllHitCdn()
    protocol = protocol or Http11KeepAlive()
    config = config or default_config(content.mode, content.videos[0].segment_duration_s)
    algorithm.reset()
    cdn.reset(seed)
    protocol.reset()
    return _Engine(algorithm, content, network, cdn, protocol, config, events, seed).run()


def run_vod_session(
    algorithm: ABRAlgorithm,
    video: VideoManifest,
    network: NetworkModel,
    cdn: CdnModel | None = None,
    protocol: ProtocolModel | None = None,
    config: PlayerConfig = PlayerConfig(),
    seed: int = 0,
    events: list[UserEvent] | tuple[UserEvent, ...] = (),
) -> SessionLog:
    """VOD session of one video (the MVP entry point)."""
    return run_session(algorithm, vod_content(video), network, cdn, protocol, config, events, seed)
