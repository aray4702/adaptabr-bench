"""Packet-level orchestrator (runs as root inside the container).

For each job it builds three network namespaces joined by virtual Ethernet
links, server <-> router <-> client:

* server egress: netem adds the scenario's RTT (data direction), random loss
  and reordering; during an outage piece it drops everything (loss 100%).
* router -> client: tbf is the bottleneck. Its rate follows the bandwidth
  trace, changed in real time at every piece boundary; its queue holds one
  RTT of traffic (bounded 20-300 ms), or 400 ms for `bufferbloat`.
* handover: at each handover time the orchestrator signals the client
  (SIGUSR1), which breaks its TCP connection as a browser does when the IP
  address changes; the outage itself is the trace's zero-bandwidth piece
  (loss 100%). QUIC connection migration is not emulated.
* competing_flow / bufferbloat: instead of halving the bandwidth as the
  simulator does, a real bulk TCP flow (Cubic) shares the link during the
  congestion windows.

Offloads (TSO/GSO/GRO) are off so netem and tbf see real packets. The client
(abrbench.packet.client) runs in the client namespace; results go to stdout
as JSON lines. Several jobs run in parallel, each with its own namespaces.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from abrbench.scenarios import NETWORKS, _grid, _trace, _windows, protocol_for

PY = sys.executable
SESSION_LIMIT_S = 1200.0


def sh(*cmd: str, check: bool = True) -> None:
    subprocess.run(cmd, check=check, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL if not check else None)


def ns(name: str, *cmd: str, check: bool = True) -> None:
    sh("ip", "netns", "exec", name, *cmd, check=check)


def network_for(job: dict):
    """(network model, base bandwidth trace, competing windows, queue ms)."""
    seed = job["seed"]
    net = NETWORKS[job["network"]].build(seed)
    trace, windows = net.trace, []
    if job["network"] in ("competing_flow", "bufferbloat"):
        key = f"congestion/{seed}"
        trace = _trace(job["network"], _grid(key))  # full bandwidth: the bulk flow takes its own share
        windows = _windows(key)
    queue_ms = 400.0 if job["network"] == "bufferbloat" else min(300.0, max(20.0, net.rtt_s * 1000))
    return net, trace, windows, queue_ms


def schedule(net, trace, horizon: float) -> list[float]:
    """Times at which any emulated property changes."""
    times = set()
    for c in range(int(horizon // trace.duration_s) + 1):
        times.update(c * trace.duration_s + t for t in trace.times_s)
    for pieces in (net.loss_pieces, net.rtt_pieces):
        times.update(p[0] for p in (pieces or ()))
    return sorted(t for t in times if t < horizon)


class Slot:
    def __init__(self, k: int) -> None:
        self.k = k
        self.s, self.r, self.c = f"s{k}", f"r{k}", f"c{k}"
        self.server_ip, self.client_ip = f"10.{k}.1.1", f"10.{k}.2.2"
        self.procs: list[subprocess.Popen] = []

    def setup(self, cc: str = "cubic", split_delay: bool = False, slow_start_after_idle: bool = True) -> None:
        k = self.k
        self.split = split_delay  # half the RTT on each direction instead of all on the data direction
        self.teardown()
        for n in (self.s, self.r, self.c):
            sh("ip", "netns", "add", n)
            ns(n, "ip", "link", "set", "lo", "up")
        sh("ip", "link", "add", f"vs{k}", "netns", self.s, "type", "veth", "peer", "name", f"vrs{k}", "netns", self.r)
        sh("ip", "link", "add", f"vrc{k}", "netns", self.r, "type", "veth", "peer", "name", f"vc{k}", "netns", self.c)
        for n, dev, addr in ((self.s, f"vs{k}", f"10.{k}.1.1/24"), (self.r, f"vrs{k}", f"10.{k}.1.2/24"),
                             (self.r, f"vrc{k}", f"10.{k}.2.1/24"), (self.c, f"vc{k}", f"10.{k}.2.2/24")):
            ns(n, "ip", "addr", "add", addr, "dev", dev)
            ns(n, "ip", "link", "set", dev, "up")
            ns(n, "ethtool", "-K", dev, "tso", "off", "gso", "off", "gro", "off", check=False)
        ns(self.s, "ip", "route", "add", "default", "via", f"10.{k}.1.2")
        ns(self.c, "ip", "route", "add", "default", "via", f"10.{k}.2.1")
        ns(self.r, "sysctl", "-qw", "net.ipv4.ip_forward=1")
        ns(self.s, "sysctl", "-qw", f"net.ipv4.tcp_congestion_control={cc}")  # the video server's
        ns(self.c, "sysctl", "-qw", "net.ipv4.tcp_congestion_control=cubic")
        if not slow_start_after_idle:
            ns(self.s, "sysctl", "-qw", "net.ipv4.tcp_slow_start_after_idle=0")

    def netem(self, rtt_s: float, loss: float, reorder: float, op: str = "change") -> None:
        down = rtt_s / 2 if getattr(self, "split", False) else rtt_s
        if getattr(self, "split", False):
            ns(self.c, "tc", "qdisc", op, "dev", f"vc{self.k}", "root", "netem", "limit", "100000",
               "delay", f"{(rtt_s - down) * 1000:.1f}ms")
        args = ["tc", "qdisc", op, "dev", f"vs{self.k}", "root", "netem", "limit", "100000",
                "delay", f"{down * 1000:.1f}ms"]
        if loss > 0:
            args += ["loss", "random", f"{loss * 100:.3f}%"]
        if reorder > 0:
            args += ["reorder", f"{reorder * 100:.2f}%"]
        ns(self.s, *args)

    def tbf(self, bps: float, queue_ms: float, op: str = "change") -> None:
        bps = max(bps, 8000.0)
        ns(self.r, "tc", "qdisc", op, "dev", f"vrc{self.k}", "root", "tbf", "rate", f"{int(bps)}bit",
           "burst", "20000", "latency", f"{queue_ms:.0f}ms")

    def teardown(self) -> None:
        for p in self.procs:
            p.kill()
        self.procs = []
        for n in (self.s, self.r, self.c):
            sh("ip", "netns", "pids", n, check=False)
            subprocess.run(f"ip netns pids {n} 2>/dev/null | xargs -r kill -9", shell=True)
            sh("ip", "netns", "del", n, check=False)


def control(slot: Slot, net, trace, windows, queue_ms: float, t0: float, stop: threading.Event,
            lateness: list[float], client: dict | None = None) -> None:
    """Apply the scenario's state at every change point, on the wall clock."""
    bulk = None
    events = [(t, "net") for t in schedule(net, trace, SESSION_LIMIT_S)]
    # A tick every second, so a host pause shows up as lateness on any network,
    # not only on those whose properties change often.
    events += [(float(t), "tick") for t in range(1, int(SESSION_LIMIT_S))]
    events += [(h, "handover") for h, _outage in net.handovers]
    for a, b in windows:
        events += [(a, "bulk_on"), (b, "bulk_off")]
    events.sort()
    last = None
    for t, kind in events:
        wait = t0 + t - time.time()
        if wait > 0 and stop.wait(wait):
            break
        if stop.is_set():
            break
        lateness.append(max(0.0, time.time() - (t0 + t)))
        if kind == "net":
            bw = trace.piece_at(t)[0]
            state = (bw, net.base_rtt_at(t), net.loss_at(t))
            if state == last:
                continue
            outage = bw <= 0
            if last is None or last[1:] != state[1:] or (last[0] <= 0) != outage:
                slot.netem(state[1], 1.0 if outage else state[2], net.reorder_rate)
            if not outage:
                slot.tbf(bw, queue_ms)
            last = state
        elif kind == "handover" and client and client.get("pid"):
            try:
                os.kill(client["pid"], signal.SIGUSR1)
            except ProcessLookupError:
                pass
        elif kind == "bulk_on" and bulk is None:
            bulk = subprocess.Popen(["ip", "netns", "exec", slot.c, PY, "-c",
                                     "import socket,sys\ns=socket.create_connection((sys.argv[1],9000))\n"
                                     "while s.recv(1<<16): pass", slot.server_ip],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif kind == "bulk_off" and bulk is not None:
            bulk.kill()
            bulk = None
    if bulk is not None:
        bulk.kill()


def run_job(slot: Slot, job: dict) -> dict:
    net, trace, windows, queue_ms = network_for(job)
    cc = protocol_for(job["protocol"]).congestion_control
    slot.setup(cc, split_delay=job.get("clean", False), slow_start_after_idle=job.get("ssr", True))
    try:
        bw0 = trace.piece_at(0.0)[0]
        slot.netem(net.base_rtt_at(0.0), 1.0 if bw0 <= 0 else net.loss_at(0.0), net.reorder_rate, op="add")
        slot.tbf(bw0 if bw0 > 0 else trace.bandwidth_bps[1], queue_ms, op="add")
        srv = subprocess.Popen(["ip", "netns", "exec", slot.s, PY, "-m", "abrbench.packet.server",
                                "--host", slot.server_ip, *(["--nodelay"] if job.get("clean") else [])],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        slot.procs.append(srv)
        time.sleep(1.5)
        t0 = time.time() + 1.0
        stop, lateness, client = threading.Event(), [], {}
        ctl = threading.Thread(target=control, args=(slot, net, trace, windows, queue_ms, t0, stop, lateness, client),
                               daemon=True)
        ctl.start()
        # `ip netns exec` execs the client, so this pid is the client's (for the handover signal).
        proc = subprocess.Popen(["ip", "netns", "exec", slot.c, PY, "-m", "abrbench.packet.client",
                                 "--job", json.dumps(job), "--host", slot.server_ip, "--t0", repr(t0)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        client["pid"] = proc.pid
        try:
            stdout, stderr = proc.communicate(timeout=SESSION_LIMIT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        finally:
            stop.set()
            ctl.join(5)
        if proc.returncode != 0:
            return {**job, "error": stderr.strip().splitlines()[-1] if stderr.strip() else "client failed"}
        out = json.loads(stdout.strip().splitlines()[-1])
        lat = sorted(lateness) or [0.0]
        out["control_late_p50_ms"] = lat[len(lat) // 2] * 1000
        out["control_late_max_ms"] = lat[-1] * 1000
        out["queue_ms"] = queue_ms
        out["server_cc"] = cc
        return out
    except subprocess.TimeoutExpired:
        return {**job, "error": f"session exceeded {SESSION_LIMIT_S:.0f} s"}
    finally:
        slot.teardown()


HOST_PAUSE_MS = 5000  # a control-loop delay above this means the host was paused


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", required=True, help="JSON file: list of {network, protocol, algorithm, seed}")
    ap.add_argument("--parallel", type=int, default=8)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    jobs = json.load(open(args.jobs))
    def key(j: dict) -> tuple:  # everything that makes a job distinct
        return (j["network"], j["protocol"], j["algorithm"], j["seed"], j.get("cdn", "all_hit"), j.get("mode", "vod"),
                j.get("behaviour"), j.get("published", False), j.get("clean", False), j.get("ssr", True))

    done = set()
    if os.path.exists(args.out):  # resume
        for line in open(args.out):
            r = json.loads(line)
            if "error" not in r:
                done.add(key(r))
    jobs = [j for j in jobs if key(j) not in done]
    print(f"{len(jobs)} jobs to run, {args.parallel} in parallel", flush=True)
    slots = [Slot(k + 1) for k in range(args.parallel)]
    free = list(slots)
    lock = threading.Lock()
    out = open(args.out, "a")
    t_start = time.time()
    count = [0]

    def work(job: dict) -> None:
        with lock:
            slot = free.pop()
        try:
            res = run_job(slot, job)
        finally:
            with lock:
                free.append(slot)
        late = res.get("control_late_max_ms", 0)
        if "error" not in res and late > HOST_PAUSE_MS:
            # The host stopped (e.g. the Mac slept): wall-clock time kept running while the
            # player could not, so the session is not a measurement. Mark it; resume reruns it.
            res = {**job, "error": f"host paused {late / 1000:.0f}s during the session; discarded"}
        with lock:
            out.write(json.dumps(res) + "\n")
            out.flush()
            count[0] += 1
            tag = "ERROR " + res["error"] if "error" in res else f"qoe {res['qoe']:.2f}"
            print(f"[{count[0]}/{len(jobs)} {time.time() - t_start:5.0f}s] {job['network']} {job['protocol']} "
                  f"{job.get('cdn', '')} {job['algorithm']} s{job['seed']}: {tag}", flush=True)

    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        list(pool.map(work, jobs))


if __name__ == "__main__":
    main()
