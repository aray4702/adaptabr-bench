"""Real-time player for the packet-level layer (runs in the client namespace).

Reuses the chunk-level player (abrbench/sim/player.py) for everything except
the download: the buffer, stalls, startup and the algorithm's observation are
computed exactly as in the simulator, but each segment is fetched over a real
connection and its timing comes from the wall clock. The player's clock is
held to the wall clock: when the simulated player would idle (buffer full),
the client sleeps until that time before the next request.

Continuous playback (no user events), in VOD, live or low-latency live (the
job's "mode"). In low-latency live each segment is one HTTP/1.1 request that
the server answers chunk by chunk as the encoder produces them (LL-DASH
chunked transfer): the client gives the server each chunk's availability
time on the wall clock. The CDN model of the job (default: every request a
hit) decides each request's server delay and rate cap, which the server
applies. A network handover (SIGUSR1 from the orchestrator, at the handover
time) breaks the TCP connection, as a browser does on an IP address change:
the request in flight fails and is retried on a new connection.

A response counts only when every byte has arrived. (Python's http.client
returns a cut-off body as if it were complete; before this check, the
segment in flight at a handover was counted as downloaded.)
"""

from __future__ import annotations

import argparse
import asyncio
import http.client
import json
import signal
import socket
import ssl
import sys
import threading
import time

from abrbench.sim.metrics import compute_metrics
from abrbench.sim.player import SegmentLog, _Engine, default_config
from abrbench.scenarios import cdn_for, protocol_for
from abrbench.types import PlaybackMode, RequestRecord


class Clock:
    def __init__(self, t0: float) -> None:
        self.t0 = t0

    def now(self) -> float:
        return time.time() - self.t0


def _tls_client_context() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # self-signed test certificate inside the container
    return ctx


def _json_or_none(text):
    try:
        v = json.loads(text) if text else None
    except ValueError:
        return None
    return v if isinstance(v, dict) and v else None


def _path(size: int, delay: float, cap: float | None, chunks: tuple | None = None) -> str:
    q = [f"d={delay:.3f}"] if delay > 0 else []
    if cap:
        q.append(f"r={cap:.0f}")
    if chunks:  # (count, wall-clock time chunk 0 exists, seconds between chunks)
        k, a, step = chunks
        q.append(f"k={k}&a={a:.4f}&s={step:.4f}")
    return f"/seg/{size}" + ("?" + "&".join(q) if q else "")


class ShortRead(Exception):
    """The response ended before all of its bytes arrived (connection broken)."""


class Aborted(Exception):
    """The player cancelled the request at its deadline (a user event: seek, swipe)."""

    def __init__(self, got: int, at: float, first: float | None) -> None:
        super().__init__(f"aborted after {got} bytes")
        self.got, self.at, self.first = got, at, first


class TcpFetcher:
    """HTTPS/1.1 over TCP (kernel Cubic). With keep_alive=False every request
    opens a new connection (TCP + TLS 1.3 handshakes, 2 RTTs)."""

    def __init__(self, host: str, clock: Clock, keep_alive: bool, first_byte_timing: bool = False) -> None:
        self.host, self.clock, self.keep_alive = host, clock, keep_alive
        # first_byte_timing: record when each chunk's first bytes arrive (dash.js times
        # chunks from there), reading whatever has arrived instead of whole blocks.
        self.first_byte_timing = first_byte_timing
        self.starts: list[float] = []
        self.deadline: float | None = None  # clock time at which the player cancels the request
        self.ctx = _tls_client_context()
        self.conn: http.client.HTTPSConnection | None = None
        self.connections = 0
        self.retries = 0
        self.send_info: dict | None = None  # server TCP_INFO as it started / finished the last response
        self.end_info: dict | None = None

    def network_changed(self) -> None:
        """Handover: the connection's path is gone (signal handler, main thread)."""
        self.handovers = getattr(self, "handovers", 0) + 1
        if self.conn is not None and self.conn.sock is not None:
            try:
                self.conn.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def reset(self) -> None:
        if self.conn is not None:
            self.conn.close()
        self.conn = None

    def get(self, size: int, delay: float = 0.0, cap: float | None = None,
            chunks: tuple | None = None) -> tuple[float, float, list[float]]:
        """Fetch `size` bytes. Returns (first-byte time, end time, the time each
        chunk finished) on the clock; one chunk unless `chunks` is given."""
        path = _path(size, delay, cap, chunks)
        k = chunks[0] if chunks else 1
        bounds = [size * (j + 1) // k for j in range(k)]
        for attempt in range(6):
            try:
                if self.conn is None:
                    self.conn = http.client.HTTPSConnection(self.host, 443, context=self.ctx, timeout=120)
                    self.connections += 1
                hdr = {"Connection": "keep-alive" if self.keep_alive else "close"}
                self.conn.request("GET", path, headers=hdr)
                resp = self.conn.getresponse()
                first = self.clock.now()
                self.send_info = _json_or_none(resp.getheader("X-TCP-Info"))
                tail = b""
                got, ends, starts = 0, [], []
                while got < size:
                    want = min(65536, bounds[len(ends)] - got)
                    if self.deadline is not None:
                        left = self.deadline - self.clock.now()
                        if left <= 0:
                            raise Aborted(got, self.clock.now(), first)
                        self.conn.sock.settimeout(max(0.005, left))
                    try:
                        block = resp.read1(want) if self.first_byte_timing else resp.read(want)
                    except (TimeoutError, socket.timeout):
                        if self.deadline is not None and self.clock.now() >= self.deadline - 1e-3:
                            raise Aborted(got, self.clock.now(), first) from None
                        raise
                    if not block:
                        raise ShortRead(f"{got} of {size} bytes")
                    if len(starts) == len(ends):
                        starts.append(self.clock.now())
                    got += len(block)
                    tail = (tail + block)[-96:]
                    if got >= bounds[len(ends)]:
                        ends.append(self.clock.now())
                end = ends[-1] if ends else self.clock.now()
                self.starts = starts
                if self.deadline is not None:
                    self.conn.sock.settimeout(120)
                self.end_info = _json_or_none(tail.decode(errors="ignore").strip())
                if not self.keep_alive:
                    self.conn.close()
                    self.conn = None
                return first, end, ends or [end]
            except (OSError, http.client.HTTPException, ShortRead):
                self.retries += 1
                if self.conn is not None:
                    self.conn.close()
                self.conn = None
        raise RuntimeError("request failed 6 times")


class QuicFetcher:
    """HTTP/3 over QUIC (aioquic, Cubic), one connection kept open."""

    def __init__(self, host: str, clock: Clock) -> None:
        self.host, self.clock = host, clock
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.client = None
        self.connections = 0
        self.retries = 0

    async def _connect(self):
        from aioquic.asyncio.client import connect
        from aioquic.asyncio.protocol import QuicConnectionProtocol
        from aioquic.h3.connection import H3_ALPN, H3Connection
        from aioquic.h3.events import DataReceived, HeadersReceived
        from aioquic.quic.configuration import QuicConfiguration

        clock = self.clock

        class H3Client(QuicConnectionProtocol):
            def __init__(self, *args, **kwargs) -> None:
                super().__init__(*args, **kwargs)
                self.http = H3Connection(self._quic)
                self.waiting: dict[int, dict] = {}

            def quic_event_received(self, event) -> None:
                for ev in self.http.handle_event(event):
                    st = self.waiting.get(getattr(ev, "stream_id", None))
                    if st is None:
                        continue
                    if isinstance(ev, (HeadersReceived, DataReceived)) and st["first"] is None:
                        st["first"] = clock.now()
                    if getattr(ev, "stream_ended", False) and not st["done"].done():
                        st["done"].set_result(clock.now())

            async def get(self, path: str):
                sid = self._quic.get_next_available_stream_id()
                st = {"first": None, "done": self._loop.create_future()}
                self.waiting[sid] = st
                self.http.send_headers(sid, [(b":method", b"GET"), (b":scheme", b"https"),
                                             (b":authority", b"bench-server"), (b":path", path.encode())],
                                       end_stream=True)
                self.transmit()
                end = await st["done"]
                del self.waiting[sid]
                return st["first"], end

        config = QuicConfiguration(is_client=True, alpn_protocols=H3_ALPN, verify_mode=ssl.CERT_NONE,
                                   congestion_control_algorithm="cubic", idle_timeout=600.0)
        self._cm = connect(self.host, 443, configuration=config, create_protocol=H3Client)
        self.client = await self._cm.__aenter__()
        self.connections += 1

    async def _get(self, path: str):
        if self.client is None:
            await self._connect()
        return await asyncio.wait_for(self.client.get(path), timeout=300)

    def reset(self) -> None:
        pass

    def get(self, size: int, delay: float = 0.0, cap: float | None = None,
            chunks: tuple | None = None) -> tuple[float, float, list[float]]:
        if chunks:
            raise NotImplementedError("chunked delivery is tested over HTTP/1.1 only")
        first, end = asyncio.run_coroutine_threadsafe(self._get(_path(size, delay, cap)), self.loop).result()
        return first, end, [end]


class RealTimeEngine(_Engine):
    def __init__(self, *args, clock: Clock, fetcher, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.clock = clock
        self.fetcher = fetcher
        self.decision_s = 0.0
        self.transport: list[tuple[dict | None, dict | None]] = []  # server TCP_INFO per segment

    def _download(self, waited: float) -> None:
        v = self.video_m
        seg, dur = self.seg, self.dur
        obs = self._observation()
        self.events_since_decision = []
        d0 = time.perf_counter()
        decision = self.algo.decide(obs)
        self.decision_s += time.perf_counter() - d0
        q = decision.quality
        # Playback rate, as the simulator sets it (live only).
        explicit_rate = decision.playback_rate != 1.0 or getattr(self.algo, "controls_rate", False)
        if self.live and explicit_rate:
            self.rate = min(2.0, max(0.5, decision.playback_rate))
        elif self.live and self.cfg.catchup:
            self.rate = self._catchup_rate()
        size = v.segment_sizes[seg][q]

        now = self.clock.now()
        if now < self.t:  # the simulated player idled: wait for real time to catch up
            time.sleep(self.t - now)
            now = self.clock.now()
        if now > self.t:  # decision time and scheduling delay pass on the player clock too
            if self.advance(now):
                return
        t_req = self.t
        buffer_before, stall_before = self.buffer, self.stall_time()

        age = t_req - self.seg_available(seg) if self.live else None
        resp = self.cdn.respond(seg, q, t_req, age_s=age, video=self.video)
        if resp.new_connection:
            self.fetcher.reset()
        k = self.content.chunks_per_segment if self._chunked() else 1
        chunks = None
        if k > 1:
            avail = [self.chunk_available(seg, j, k) for j in range(k)]
            chunks = (k, self.clock.t0 + avail[0], dur / k)
        # A user event (seek, swipe) cancels the request in flight, as the simulator does.
        if hasattr(self.fetcher, "deadline"):
            self.fetcher.deadline = self.events[self.ev_i].time_s if self.ev_i < len(self.events) else None
        try:
            first, end, ends = self.fetcher.get(size, resp.server_delay_s, resp.rate_cap_bps, chunks)
        except Aborted as ab:
            self.fetcher.reset()
            self.advance(max(ab.at, self.t))
            first = ab.first if ab.first is not None else t_req
            self.log.aborted_bytes += ab.got
            self.log.total_bytes += ab.got
            self.log.segments.append(SegmentLog(
                index=seg, quality=q, bitrate_bps=v.bitrates_bps[q], request_time_s=t_req, ttfb_s=first - t_req,
                transfer_time_s=self.t - first, wait_before_s=waited, buffer_before_s=buffer_before,
                buffer_after_s=self.buffer, stall_s=self.stall_time() - stall_before, cdn_hit=resp.hit,
                video=self.video, aborted=True, size_bytes=int(ab.got), abandoned=False))
            return
        end = max(end, t_req)
        first = min(max(first, t_req), end)
        starts = getattr(self.fetcher, "starts", []) if getattr(self.fetcher, "first_byte_timing", False) else []
        active, prev = 0.0, first
        for j, e in enumerate(ends):
            e = max(e, prev)
            if k > 1 and len(starts) == len(ends):
                start = min(max(prev, starts[j]), e)  # from the chunk's first bytes (dash.js)
            else:
                start = max(prev, avail[j]) if k > 1 and j > 0 else prev
            active += max(0.0, e - start)
            if self.advance(e):  # the session ended during this request
                return
            self._add_media(dur / len(ends))
            prev = e
            if self.live and self.cfg.catchup and not explicit_rate and k > 1:
                self.rate = self._catchup_rate()
        self.log.total_bytes += size
        rec = RequestRecord(segment_index=seg, quality=q, size_bytes=size, request_time_s=t_req,
                            ttfb_s=first - t_req, transfer_time_s=end - first, active_transfer_time_s=active)
        self.history.append(rec)
        send_info, end_info = getattr(self.fetcher, "send_info", None), getattr(self.fetcher, "end_info", None)
        self.transport.append((send_info, end_info))
        inner = getattr(self.algo, "primary", self.algo)
        if hasattr(inner, "observe_transport"):
            inner.observe_transport(rec, send_info, end_info)
        self.log.segments.append(SegmentLog(
            index=seg, quality=q, bitrate_bps=v.bitrates_bps[q], request_time_s=t_req, ttfb_s=first - t_req,
            transfer_time_s=end - first, wait_before_s=waited, buffer_before_s=buffer_before,
            buffer_after_s=self.buffer, stall_s=self.stall_time() - stall_before, cdn_hit=resp.hit,
            video=self.video, size_bytes=size))
        self.last_quality = q
        self.seg += 1


def session_inputs(job: dict):
    """(content, config, events) for a job: the matrix's case for the job's mode and behaviour
    (continuous playback unless the job names another)."""
    from abrbench.scenarios import BEHAVIOURS
    mode = PlaybackMode(job.get("mode", "vod"))
    content, events, overrides = BEHAVIOURS[(mode, job.get("behaviour", "continuous"))].build(job["seed"])
    config = default_config(mode, content.videos[0].segment_duration_s, **overrides)
    return content, config, events


def packet_algorithms(model: str | None = None, published: bool = False) -> list:
    """The matrix algorithms, as the real-time player can run them: it cannot
    cancel a request because a download is slow, and has no progress events
    during a download, so dash.js runs without AbandonRequestsRule (@2), hls.js
    without emergency abandonment and Shaka without progress samples (both @1).
    The learned algorithms are the versions the earlier testbed sessions played
    (models/sim010/, fugu_lite@1) unless `published`. Plus Fugu (TCP statistics
    needed), when a model is given."""
    from abrbench.algorithms import BBA, DashDynamic, GuardedAlgorithm
    from abrbench.algorithms.players import HlsJs, Shaka
    from abrbench.matrix import algorithms

    from abrbench.learned.fugu import FuguLite
    from abrbench.learned.nn import MODELS_DIR
    from abrbench.learned.pensieve import Pensieve

    # The testbed sessions were played with the models trained on simulator
    # 0.1.0; they are kept in models/sim010/ so those sessions can be
    # re-simulated with the same policies now the published models are
    # retrained.
    kept = MODELS_DIR / "sim010"
    swap = {"dashjs-dynamic": lambda: GuardedAlgorithm(DashDynamic(abandon_requests_rule=False), BBA()),
            "hlsjs": lambda: GuardedAlgorithm(HlsJs(abandonment=False), BBA()),
            "shaka": lambda: GuardedAlgorithm(Shaka(progress_samples=False), BBA())}
    if not published:
        swap["fugu_lite"] = lambda: GuardedAlgorithm(FuguLite(kept / "fugu_lite.npz", min_fraction=None), BBA(),
                                                     budget_s=1.0)
        swap["pensieve"] = lambda: GuardedAlgorithm(Pensieve(kept / "pensieve.npz"), BBA())
    algos = [swap[a.label.split("@")[0]]() if a.label.split("@")[0] in swap else a for a in algorithms()]
    if model:
        from pathlib import Path

        from abrbench.sota.fugu import Fugu
        algos.append(GuardedAlgorithm(Fugu(Path(model)), BBA(), budget_s=1.0))
    return algos


def run(job: dict, host: str, t0: float) -> dict:
    algo = next(a for a in packet_algorithms(job.get("fugu_model"), job.get("published", False))
                if a.label.split("@")[0] == job["algorithm"])
    seed = job["seed"]
    content, config, events = session_inputs(job)
    if "behaviour" not in job:
        events = ()  # the earlier suites played continuously with no events
    protocol = protocol_for(job["protocol"])
    clock = Clock(t0)
    if job["protocol"].startswith("http/3"):
        fetcher = QuicFetcher(host, clock)
    else:
        fetcher = TcpFetcher(host, clock, keep_alive=protocol.keep_alive, first_byte_timing=job.get("clean", False))
    if fetcher.__class__ is TcpFetcher:
        signal.signal(signal.SIGUSR1, lambda *_: fetcher.network_changed())
    algo.reset()
    cdn = cdn_for(job.get("cdn", "all_hit"))
    cdn.reset(seed)
    protocol.reset()
    # The engine needs a network model only for its name and for live latency; the
    # real network is emulated outside this process.
    from abrbench.scenarios import NETWORKS
    network = NETWORKS[job["network"]].build(seed)
    wait = t0 - time.time()
    if wait > 0:
        time.sleep(wait)
    engine = RealTimeEngine(algo, content, network, cdn, protocol, config, events, seed, clock=clock, fetcher=fetcher)
    log = engine.run()
    log.connections = fetcher.connections
    m = compute_metrics(log).as_dict()
    return {**job, "algorithm_label": algo.label, **m, "retries": fetcher.retries,
            "handover_signals": getattr(fetcher, "handovers", 0),
            "decision_total_s": engine.decision_s,
            "segments": [[s.quality, round(s.request_time_s, 4), round(s.ttfb_s, 4), round(s.transfer_time_s, 4),
                          s.size_bytes, round(s.buffer_before_s, 3), round(s.stall_s, 3)] for s in log.segments],
            **({"tcp": engine.transport, "fallbacks": algo.stats.fallbacks}
               if any(i for pair in engine.transport for i in pair) else {})}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True, help="JSON: network, protocol, algorithm, seed")
    ap.add_argument("--host", required=True)
    ap.add_argument("--t0", type=float, required=True)
    args = ap.parse_args()
    out = run(json.loads(args.job), args.host, args.t0)
    sys.stdout.write(json.dumps(out) + "\n")


if __name__ == "__main__":
    main()
