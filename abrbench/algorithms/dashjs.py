"""dash.js default ABR logic (the "dynamic" hybrid), reimplemented from the
dash.js source (development branch, read 2026-12-21).

* Throughput rule: EWMA throughput estimate x 0.9 (bandwidthSafetyFactor),
  highest level at or below it (ThroughputRule.js).
* BOLA rule: BOLA with dash.js parameters, startup state and the BOLA-O check
  (BolaRule.js; see abrbench/algorithms/bola.py).
* Switching (AbrController._updateDynamicAbrStrategy): start on the throughput
  rule; use BOLA once the buffer reaches hybridSwitchBufferTime (12 s), and go
  back to throughput only when it falls below half of that (6 s). Between 6 and
  12 s the current rule is kept (hysteresis).

* InsufficientBufferRule (on by default; version 2 of this class): caps the
  quality at the level that fits
      average throughput x 0.7 x buffer / segment duration
  (no 0.9 factor: it uses the average, not the "safe", throughput), and picks
  the lowest level when the buffer is empty. It does not act until 2 segments
  have been appended (segmentIgnoreCount; dash.js resets this on seek).
  Formula, gate and the 0.7 / 2 defaults are from InsufficientBufferRule.js and
  Settings.js.
* Combining rules: ABRRulesCollection keeps, within the highest priority level
  present, the request with the lowest bitrate. All rules are assumed to have
  the same priority, so the result is the minimum of the active rule (throughput
  or BOLA) and InsufficientBufferRule. The priority defaults were not checked.

Not modelled: SwitchHistoryRule and AbandonRequestsRule (also on by default).
The simulator cannot abandon a download, so AbandonRequestsRule would have
nothing to act on.
"""

from __future__ import annotations

import math

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.algorithms.bola import BOLA, dashjs_safe_throughput, dashjs_samples, quality_for_throughput
from abrbench.algorithms.estimators import dashjs_ewma
from abrbench.types import Decision, DownloadProgress, Observation, PlaybackMode


class DashThroughputRule(ABRAlgorithm):
    name = "dashjs-throughput"
    version = "1"

    def __init__(self, safety: float = 0.9) -> None:
        self.safety = safety

    def decide(self, obs: Observation) -> Decision:
        return Decision(quality_for_throughput(obs.bitrates_bps, dashjs_safe_throughput(obs, self.safety)))


class InsufficientBufferRule(ABRAlgorithm):
    """dash.js InsufficientBufferRule as a quality cap."""

    name = "dashjs-insufficient-buffer"
    version = "1"

    def __init__(self, throughput_safety_factor: float = 0.7, segment_ignore_count: int = 2) -> None:
        self.safety = throughput_safety_factor
        self.ignore_count = segment_ignore_count
        self.appended = 0  # segments appended since start or the last seek/join

    def reset(self) -> None:
        self.appended = 0

    def observe(self, obs: Observation) -> None:
        """Count appended segments; restart the count on a seek or join (dash.js
        resets segmentIgnoreCount on seek)."""
        flushes = {"seek", "swipe_away", "channel_switch"}
        if any(e.type.value in flushes for e in obs.user_events):
            self.appended = 0
        elif obs.history:
            self.appended += 1

    def cap(self, obs: Observation) -> int | None:
        """Highest quality allowed, or None when the rule does not act."""
        if obs.mode == PlaybackMode.LL_LIVE:  # dash.js skips this rule in low-latency mode
            return None
        if self.appended < self.ignore_count:
            return None
        if obs.buffer_s <= 0:
            return 0
        bitrate = dashjs_ewma(dashjs_samples(obs)) * self.safety * obs.buffer_s / obs.segment_duration_s
        if bitrate <= 0:
            return None
        return quality_for_throughput(obs.bitrates_bps, bitrate)

    def decide(self, obs: Observation) -> Decision:
        self.observe(obs)
        cap = self.cap(obs)
        return Decision(len(obs.bitrates_bps) - 1 if cap is None else cap)


class DashDynamic(ABRAlgorithm):
    name = "dashjs-dynamic"

    def __init__(self, hybrid_switch_buffer_s: float = 12.0, insufficient_buffer_rule: bool = True,
                 abandon_requests_rule: bool = True, stable_buffer_s: float = 18.0) -> None:
        self.switch_on_s = hybrid_switch_buffer_s
        self.switch_off_s = 0.5 * hybrid_switch_buffer_s
        self.throughput = DashThroughputRule()
        self.bola = BOLA(startup_throughput=True, bola_o=True)
        self.insufficient = InsufficientBufferRule() if insufficient_buffer_rule else None
        # @1: throughput/BOLA switch only. @2: adds InsufficientBufferRule.
        # @3: adds AbandonRequestsRule.
        self.abandon = abandon_requests_rule and insufficient_buffer_rule
        self.version = "3" if self.abandon else "2" if insufficient_buffer_rule else "1"
        self.progress_interval_s = 0.05 if self.abandon else None  # XHR progress events
        self.stable_buffer_s = stable_buffer_s
        self.reset()

    def reset(self) -> None:
        self.using_bola = False
        self.bola_decisions = 0
        self.capped_decisions = 0
        self.abandoned: set[int] = set()
        self.abandon_until_s = -math.inf
        self.traces: list[tuple[float, float]] = []  # (seconds, bytes) per progress event
        self.trace_req: tuple[int, float] | None = None
        self.trace_last = (0.0, 0.0)
        if self.insufficient is not None:
            self.insufficient.reset()

    def decide(self, obs: Observation) -> Decision:
        threshold = self.switch_off_s if self.using_bola else self.switch_on_s
        self.using_bola = obs.buffer_s >= threshold
        if self.using_bola:
            self.bola_decisions += 1
            q = self.bola.decide(obs).quality
        else:
            q = self.throughput.decide(obs).quality
        if self.insufficient is not None:
            self.insufficient.observe(obs)
            cap = self.insufficient.cap(obs)
            if cap is not None and cap < q:
                self.capped_decisions += 1
                q = cap
        # After an abandonment, only down-switches for abandonLoadTimeout (10 s).
        if obs.now_s < self.abandon_until_s and obs.last_quality is not None and q > obs.last_quality:
            q = obs.last_quality
        return Decision(q)

    def on_progress(self, p: DownloadProgress) -> int | None:
        """dash.js AbandonRequestsRule (v5.3.0): progress events every 50 ms;
        from the 6th, and 0.5 s after the first byte, the throughput of the
        events after the first (which holds the request latency) predicts the
        whole download. If that takes over 1.8 segment durations, and the
        bytes left exceed the whole segment at the highest quality the
        throughput supports, abandon to that quality. Not while the buffer
        exceeds the stable buffer time (18 s), at the lowest quality, or
        twice for one segment."""
        if (p.segment_index, p.request_time_s) != self.trace_req:
            self.trace_req = (p.segment_index, p.request_time_s)
            self.traces, self.trace_last = [], (p.request_time_s, 0.0)
        if p.first_byte_s is None:
            return None
        t0, b0 = self.trace_last
        self.traces.append((p.now_s - t0, p.bytes_loaded - b0))
        self.trace_last = (p.now_s, p.bytes_loaded)
        if p.segment_index in self.abandoned or p.buffer_s > self.stable_buffer_s:
            return None
        if len(self.traces) < 6 or p.now_s - p.first_byte_s <= 0.5 or p.bytes_loaded >= p.bytes_total:
            return None
        nbytes = sum(b for _, b in self.traces[1:])
        t_ms = max(sum(d for d, _ in self.traces[1:]) * 1000, 1.0)
        kbit = round(8 * nbytes / t_ms)
        if p.quality == 0 or kbit <= 0 or p.bytes_total * 8 / kbit / 1000 < p.segment_duration_s * 1.8:
            return None
        opt = 0
        for i, b in enumerate(p.bitrates_bps):
            if b / 1000 <= kbit:
                opt = i
        if p.bytes_total - p.bytes_loaded > p.bytes_total * p.bitrates_bps[opt] / p.bitrates_bps[p.quality]:
            self.abandoned.add(p.segment_index)
            self.abandon_until_s = p.now_s + 10.0
            return opt
        return None
