"""Transport model: how fast one response travels over the emulated network.

The chunk-level simulator does not simulate packets. Each response gets a rate
cap that changes over time, and the network integrates min(link, cap). This
module builds that cap from a small set of mechanisms, each with parameters:

* Goodput efficiency: headers and framing take a share of every link
  (`efficiency`).
* Loss: a loss-based sender (Cubic) is capped at
  loss_a x MSS / R0 x (R0 / RTT)^loss_rtt_exp x p^-loss_b with R0 = 80 ms,
  the Mathis et al. form generalised to any exponents (loss_rtt_exp = 1 is
  Mathis's 1 / RTT). Cubic grows its window with elapsed time, not round
  trips, so on long paths it loses less than 1 / RTT predicts. A
  loss-insensitive sender (BBR) loses only the dropped packets:
  rate x (1 - p).
* Reordering counts as `reorder_loss` x its rate of extra loss.
* Cubic window ceiling: with request/response traffic Linux Cubic's window
  settles near a fixed number of packets (it grows with elapsed time, not
  round trips, and Linux shrinks a window the sender does not use while it
  waits for the next request), so on long paths it stays below the
  bandwidth-delay product (`ceiling_pkts`).
* Slow start: a new connection starts at `iw_pkts` and doubles its window
  every RTT; a fresh connection is also less held back by loss than a
  long-lived one (`fresh_loss_gain`).
* Outages: while the link is down, the retransmission timer backs off
  (first timeout RTT + `rto_extra_s`, then doubling). Sending resumes at the
  first timeout after the link returns, from a window of one packet.
* Competing traffic: against one bulk Cubic flow, the response gets
  `share_shallow` or `share_deep` of the link (shallow: a queue of about one
  RTT; deep: 400 ms), and a request sees `queue_seen_deep` of the deep
  queue's configured delay.

Two parameter sets exist. LEGACY reproduces simulator 0.2.0 exactly (Mathis
with constant 1.22, reordering as 0.1 x extra loss, BBR loss-blind, halved
link under competition, full queue delay for Cubic and a quarter for BBR, no
slow start, instant recovery after outages). CALIBRATED was fitted to the
packet-level sessions (results/calibration.md, abrbench/packet/calibrate.py):
Linux 6.x TCP Cubic and BBR (v1), and aioquic 1.10 for HTTP/3.
"""

from __future__ import annotations

import math
from contextlib import contextmanager
from dataclasses import dataclass, replace

INF = float("inf")
LOSS_RTT_REF_S = 0.08  # the RTT the loss response was first fitted at (loss_1pct, loss_3pct)


@dataclass(frozen=True)
class TransportFit:
    name: str
    efficiency: float = 1.0
    mss: float = 1460.0  # payload bytes per packet in the window formulas
    loss_a: float | None = 1.22  # None = loss-insensitive (BBR)
    loss_b: float = 0.5
    loss_rtt_exp: float = 1.0  # 1.0: the cap falls as 1 / RTT (Mathis)
    reorder_loss: float = 0.1
    ceiling_pkts: float | None = None
    ramp: bool = False  # slow start on new connections and after a timeout
    iw_pkts: float = 10.0
    fresh_loss_gain: float = 1.0
    rto: bool = False  # retransmission-timeout backoff during outages
    rto_extra_s: float = 0.2
    share_shallow: float = 0.5
    share_deep: float = 0.5
    queue_seen_deep: float = 1.0

    def loss_cap_bps(self, rtt_s: float, p: float) -> float | None:
        """Steady-state cap of a loss-based sender, None if loss-insensitive or no loss."""
        if self.loss_a is None or p <= 0:
            return None
        rtt = max(rtt_s, 1e-3)
        return self.loss_a * self.mss * 8 / LOSS_RTT_REF_S * (LOSS_RTT_REF_S / rtt) ** self.loss_rtt_exp \
            * p ** -self.loss_b


_LEGACY_CUBIC = TransportFit("legacy-cubic")
_LEGACY_BBR = TransportFit("legacy-bbr", loss_a=None, queue_seen_deep=0.25)
LEGACY = {"tcp-cubic": _LEGACY_CUBIC, "tcp-bbr": _LEGACY_BBR,
          "quic-cubic": _LEGACY_CUBIC, "quic-bbr": _LEGACY_BBR}

# Fitted by abrbench/packet/calibrate.py; results/calibration.json holds the
# same values (a test checks they agree). Ranges and caveats: results/calibration.md.
_TCP_CUBIC = TransportFit(
    "tcp-cubic", efficiency=0.975, mss=1448.0, loss_a=0.959, loss_b=0.61, loss_rtt_exp=0.52, reorder_loss=0.48,
    ceiling_pkts=128.0, ramp=True, fresh_loss_gain=1.38, rto=True, rto_extra_s=0.13,
    share_shallow=0.55, share_deep=0.64, queue_seen_deep=0.17)
_TCP_BBR = TransportFit(
    "tcp-bbr", efficiency=0.968, mss=1448.0, loss_a=None, loss_b=0.5, reorder_loss=4.91,
    ceiling_pkts=None, ramp=True, fresh_loss_gain=1.0, rto=True, rto_extra_s=0.13,
    share_shallow=0.82, share_deep=0.42, queue_seen_deep=0.35)
_QUIC_CUBIC = TransportFit(
    "quic-cubic", efficiency=0.937, mss=1200.0, loss_a=0.867, loss_b=0.61, loss_rtt_exp=0.52, reorder_loss=2.38,
    ceiling_pkts=None, ramp=True, fresh_loss_gain=1.0, rto=True, rto_extra_s=0.13,
    share_shallow=0.55, share_deep=0.64, queue_seen_deep=0.17)
CALIBRATED = {"tcp-cubic": _TCP_CUBIC, "tcp-bbr": _TCP_BBR, "quic-cubic": _QUIC_CUBIC,
              # Not measured (aioquic has no BBR): BBR's behaviour with QUIC's overhead.
              "quic-bbr": replace(_TCP_BBR, name="quic-bbr", efficiency=_QUIC_CUBIC.efficiency, mss=_QUIC_CUBIC.mss)}

MODELS = {"legacy": LEGACY, "calibrated": CALIBRATED}
_active = "calibrated"


def active() -> str:
    return _active


def fit_for(transport: str) -> TransportFit:
    return MODELS[_active][transport]


@contextmanager
def use_model(name: str, fits: dict | None = None):
    """Temporarily switch every new transfer to another parameter set
    (`fits` overrides some of its entries; used for comparisons and fitting)."""
    global _active
    prev, prev_models = _active, dict(MODELS)
    if fits:
        MODELS["_tmp"] = {**MODELS[name], **fits}
        name = "_tmp"
    _active = name
    try:
        yield
    finally:
        _active = prev
        MODELS.clear()
        MODELS.update(prev_models)


class TransferCaps:
    """The rate cap over time for one response starting at `start_s`.

    Called with a time t, returns (cap in bit/s, time until which it holds).
    The network also re-evaluates it at every bandwidth, loss and
    competing-traffic change.
    """

    def __init__(self, fit: TransportFit, net, start_s: float, rtt_s: float, fresh: bool,
                 server_cap_bps: float | None = None) -> None:
        self.fit, self.net = fit, net
        self.start = start_s
        self.rtt = max(rtt_s, 1e-3)
        self.fresh = fresh
        self.server_cap = server_cap_bps
        # Slow-start origins: (time, initial window in packets), ascending.
        self.ramps: list[tuple[float, float]] = [(start_s, fit.iw_pkts)] if (fit.ramp and fresh) else []
        self.dead: list[tuple[float, float]] = []  # (link back, timeout fires): nothing is sent
        self.scanned = start_s
        self.handover_times = tuple(h for h, _ in getattr(net, "handovers", ()))

    # -- outages -------------------------------------------------------------
    def _zero_run(self, t: float) -> float:
        """End of the run of zero-bandwidth pieces starting at t (t if none)."""
        trace = self.net.trace
        while True:
            bw, end = trace.piece_at(t)
            if bw > 0:
                return t
            t = end if end > t else t + 1e-9

    def _scan(self, until: float) -> None:
        if not self.fit.rto:
            self.scanned = INF
            return
        trace = self.net.trace
        x = self.scanned
        while x <= until:
            bw, end = trace.piece_at(x)
            if end <= x:
                end = x + 1e-9
            if bw > 0:
                x = end
                continue
            if any(abs(x - h) < 1e-6 for h in self.handover_times):  # the player handles handovers
                x = self._zero_run(x)
                continue
            a = max(x, self.start)
            back = self._zero_run(x)
            rto0 = self.rtt + self.fit.rto_extra_s
            while True:
                k, fire = 0, a + rto0
                while fire < back:
                    k += 1
                    fire = a + rto0 * (2 ** (k + 1) - 1)
                # another outage before the timeout fires: the backoff goes on
                nxt, y = None, back
                while y < fire:
                    bw2, e2 = trace.piece_at(y)
                    if e2 <= y:
                        e2 = y + 1e-9
                    if bw2 <= 0:
                        nxt = y
                        break
                    y = e2
                if nxt is None:
                    break
                back = self._zero_run(nxt)
            if fire > back:
                self.dead.append((back, fire))
            if self.fit.ramp:
                self.ramps.append((fire, 1.0))
            x = fire
        self.scanned = x

    # -- the cap ---------------------------------------------------------------
    def __call__(self, t: float) -> tuple[float, float]:
        fit, net = self.fit, self.net
        if t >= self.scanned:
            self._scan(t)
        for a, b in self.dead:
            if a <= t < b:
                return 0.0, b
        until = INF
        bw = net.bandwidth_at(t)
        competing, c_until = net.competing_state(t)
        until = min(until, c_until)
        share = (fit.share_deep if net.competing_deep else fit.share_shallow) if competing else 1.0
        avail = fit.efficiency * share * bw
        p = net.loss_at(t) + fit.reorder_loss * net.reorder_rate
        if fit.loss_a is None:
            cap = avail * max(0.0, 1.0 - p) if p > 0 else avail
        else:
            cap = avail
            loss_cap = fit.loss_cap_bps(self.rtt, p)
            if loss_cap is not None:
                cap = min(cap, loss_cap * (fit.fresh_loss_gain if self.fresh else 1.0))
            if fit.ceiling_pkts is not None:
                cap = min(cap, fit.ceiling_pkts * fit.mss * 8 / self.rtt)
        if self.ramps:
            origin, w0 = None, None
            for o, w in self.ramps:
                if o <= t:
                    origin, w0 = o, w
                else:
                    until = min(until, o)
                    break
            if origin is not None:
                k = int((t - origin) / self.rtt)
                ramp = w0 * 2.0 ** min(k, 60) * fit.mss * 8 / self.rtt
                if ramp < cap:
                    cap = ramp
                    until = min(until, origin + (k + 1) * self.rtt)
        if self.server_cap is not None:
            cap = min(cap, self.server_cap)
        for a, _b in self.dead:
            if a > t:
                until = min(until, a)
        return cap, until
