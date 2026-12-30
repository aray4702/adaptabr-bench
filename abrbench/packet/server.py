"""Segment server for the packet-level layer (runs in the server namespace).

* HTTPS/1.1 over TCP (TLS 1.3, keep-alive allowed) on TCP port 443.
* HTTP/3 over QUIC (aioquic) on UDP port 443.
* A bulk sender on TCP port 9000 for competing-flow scenarios: it sends until
  the receiver closes the connection.

GET /seg/<bytes>[?d=<seconds>&r=<bit/s>&k=<chunks>&a=<time>&s=<seconds>] returns
that many bytes; d delays the response (a CDN miss going to the origin) and r
paces the body (an origin or overloaded edge limiting its egress), as the
simulator's CDN model asks. k, a and s make it a low-latency live segment
sent with chunked transfer as the encoder produces it: the body is split into
k chunks, and chunk j is sent from wall-clock time a + j * s. Segment contents do not matter;
only sizes and timing do. Over TCP, the server's TCP statistics (Linux
TCP_INFO: delivery rate, cwnd, packets in flight, min RTT, RTT) as it starts
sending go in an X-TCP-Info header, and as it finishes in the last 96 bytes
of the body, for Fugu (abrbench/sota/fugu.py), as Puffer's server logs them.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import ssl
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CERT, KEY = "/opt/cert.pem", "/opt/key.pem"
BLOCK = b"\0" * 65536
TRAILER = 96
NODELAY = False  # --nodelay


def tcp_info(sock) -> dict:
    """Linux struct tcp_info fields Puffer uses (in flight as the kernel
    counts it: unacked - sacked - lost + retransmitted)."""
    try:
        b = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 232)
    except (OSError, AttributeError):
        return {}
    unacked, sacked, lost, retrans = struct.unpack_from("4I", b, 24)
    rtt, = struct.unpack_from("I", b, 68)
    cwnd, = struct.unpack_from("I", b, 80)
    min_rtt = struct.unpack_from("I", b, 148)[0] if len(b) >= 152 else 0
    rate = struct.unpack_from("Q", b, 160)[0] if len(b) >= 168 else 0
    return {"delivery_rate": rate, "cwnd": cwnd, "in_flight": unacked - sacked - lost + retrans,
            "min_rtt_us": min_rtt, "rtt_us": rtt}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:  # quiet
        pass

    def do_GET(self) -> None:
        if NODELAY:  # what production servers do (nginx: tcp_nodelay on); off in the earlier suites
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            path, _, query = self.path.partition("?")
            n = int(path.rsplit("/", 1)[1])
            q = dict(kv.split("=", 1) for kv in query.split("&") if "=" in kv)
            delay, cap = float(q.get("d", 0)), float(q.get("r", 0))
            k, a, step = int(q.get("k", 1)), float(q.get("a", 0)), float(q.get("s", 0))
        except ValueError:
            self.send_error(404)
            return
        if delay > 0:
            time.sleep(delay)
        self.send_response(200)
        self.send_header("Content-Length", str(n))
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("X-TCP-Info", json.dumps(tcp_info(self.connection), separators=(",", ":")))
        self.end_headers()
        body = max(0, n - TRAILER)
        t0, sent = time.monotonic(), 0
        # Chunk boundaries (the client splits the body the same way); one chunk unless k > 1.
        bounds = [n * (j + 1) // k for j in range(k)] if k > 1 else [n]
        j = 0
        while body > 0:
            if k > 1 and sent >= (bounds[j - 1] if j else 0):
                wait = a + j * step - time.time()  # chunk j does not exist yet
                if wait > 0:
                    self.wfile.flush()
                    time.sleep(wait)
                j += 1
            limit = (bounds[j - 1] if k > 1 else n) - sent
            m = min(body, limit, len(BLOCK) if cap <= 0 else 16384)
            self.wfile.write(BLOCK[:m])
            body -= m
            sent += m
            if cap > 0:
                wait = t0 + sent * 8 / cap - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
        if k > 1 and j < k:  # the trailer is the last chunk's end: wait for that chunk too
            wait = a + (k - 1) * step - time.time()
            if wait > 0:
                self.wfile.flush()
                time.sleep(wait)
        tail = min(n, TRAILER)
        if tail:
            self.wfile.flush()
            info = json.dumps(tcp_info(self.connection), separators=(",", ":")).encode()
            self.wfile.write(info[:tail].ljust(tail, b" "))


def serve_https(host: str) -> None:
    httpd = ThreadingHTTPServer((host, 443), Handler)
    httpd.daemon_threads = True
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(CERT, KEY)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    httpd.serve_forever()


def serve_bulk(host: str) -> None:
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    # The competing flow stands for other users' traffic: always Cubic, whatever the
    # video server uses (accepted sockets inherit this).
    srv.setsockopt(socket.IPPROTO_TCP, getattr(socket, "TCP_CONGESTION", 13), b"cubic")
    srv.bind((host, 9000))
    srv.listen()

    def pump(conn: socket.socket) -> None:
        try:
            while True:
                conn.sendall(BLOCK)
        except OSError:
            pass
        finally:
            conn.close()

    while True:
        conn, _ = srv.accept()
        threading.Thread(target=pump, args=(conn,), daemon=True).start()


async def serve_h3(host: str) -> None:
    from aioquic.asyncio import QuicConnectionProtocol, serve
    from aioquic.h3.connection import H3_ALPN, H3Connection
    from aioquic.h3.events import HeadersReceived
    from aioquic.quic.configuration import QuicConfiguration
    from aioquic.quic.events import ProtocolNegotiated

    class H3Server(QuicConnectionProtocol):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            self._http: H3Connection | None = None

        def quic_event_received(self, event) -> None:
            if isinstance(event, ProtocolNegotiated) and event.alpn_protocol in H3_ALPN:
                self._http = H3Connection(self._quic)
            if self._http is None:
                return
            for ev in self._http.handle_event(event):
                if isinstance(ev, HeadersReceived):
                    path = dict(ev.headers).get(b":path", b"/seg/0").decode()
                    n = int(path.rsplit("/", 1)[1])
                    self._http.send_headers(ev.stream_id, [(b":status", b"200"),
                                                           (b"content-length", str(n).encode())])
                    self._http.send_data(ev.stream_id, b"\0" * n, end_stream=True)
                    self.transmit()

    config = QuicConfiguration(is_client=False, alpn_protocols=H3_ALPN, congestion_control_algorithm="cubic")
    config.load_cert_chain(CERT, KEY)
    await serve(host, 443, configuration=config, create_protocol=H3Server)
    await asyncio.Event().wait()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--nodelay", action="store_true", help="turn Nagle's algorithm off (TCP_NODELAY)")
    args = ap.parse_args()
    global NODELAY
    NODELAY = args.nodelay
    threading.Thread(target=serve_https, args=(args.host,), daemon=True).start()
    threading.Thread(target=serve_bulk, args=(args.host,), daemon=True).start()
    asyncio.run(serve_h3(args.host))


if __name__ == "__main__":
    main()
