"""Quality-selection logic of three open-source players, reimplemented from
their source (read 2026-12-21: hls.js master, Shaka Player main, AndroidX
Media3 release). Only the ABR decision is reproduced, not the whole player;
what is left out is listed per class.

All three estimate throughput from completed downloads and are given the
same Observation as every other algorithm here.
"""

from __future__ import annotations

import math

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.algorithms.estimators import dashjs_ewma
from abrbench.types import Decision, DownloadProgress, Observation


def _mean_ttfb(obs: Observation, n: int = 5) -> float:
    return _mean_ttfb_hist(obs.history, n)


def _mean_ttfb_hist(history, n: int = 5) -> float:
    recent = history[-n:]
    return sum(r.ttfb_s for r in recent) / len(recent) if recent else 0.0


class HlsJs(ABRAlgorithm):
    """hls.js AbrController (getNextABRAutoLevel / findBestLevel, and
    _abandonRulesCheck; v1.7.5).

    * Estimate: two EWMAs of per-fragment throughput (half-lives 3 s and 9 s,
      weighted by load time, zero-bias corrected), the lower one; 500 kbps
      before the first sample. Samples exclude TTFB.
    * A level is acceptable if bandwidth x factor >= its bitrate (factor 0.95,
      or 0.7 for an up-switch) and its fetch time (TTFB + bits / adjusted
      bandwidth) fits before the buffer runs out. Pass 1 allows no extra
      starvation; pass 2 allows min(segment duration, 4 s). In live, the
      fetch-time check is skipped. Highest acceptable level wins; if none,
      the lowest.
    * First fragment: factors 1, starvation budget = buffer / 2 + 4 s.
    * Emergency abandonment (@2), checked every 100 ms once a fragment above
      the lowest level has loaded for half its duration: if finishing it would
      take longer than the buffer lasts, find the highest lower level that
      would arrive in time; if that is faster than finishing, record a
      partial bandwidth sample, force that level for the next fragment, and
      abort now (if finishing would take more than twice as long) or after
      the lower level's load time. An abort re-requests the fragment at the
      lowest level that fits (in practice level 0) and resets the estimator
      to that level's bitrate. Level 0 is never aborted to.
    * LL-HLS partial segments: each part is a bandwidth sample of its own,
      load time minus min(TTFB, estimated TTFB) (onFragBuffered), so the
      server's hold before a part exists does not count; modelled as the
      segment's active transfer time. Segments fetched whole are unchanged.
    Not modelled: codec/resolution filters, the startup codec tier logic,
    playlist load times (a level never loaded costs one extra TTFB).
    """

    name = "hlsjs"

    def __init__(self, bw_factor: float = 0.95, bw_up_factor: float = 0.7,
                 max_starvation_delay_s: float = 4.0, default_estimate_bps: float = 5e5,
                 abandonment: bool = True) -> None:
        self.bw_factor = bw_factor
        self.bw_up_factor = bw_up_factor
        self.max_starvation = max_starvation_delay_s
        self.initial_estimate = default_estimate_bps
        self.abandonment = abandonment
        self.version = "2" if abandonment else "1"
        self.progress_interval_s = 0.1 if abandonment else None
        self.reset()

    def reset(self) -> None:
        self.default_estimate = self.initial_estimate
        self.reset_from = 0  # history index the estimator starts from (after an abort)
        self.extra: list[tuple[int, float, float]] = []  # (history position, bit/s, seconds) partial samples
        self.forced: int | None = None
        self.pending: tuple[int, float, int] | None = None  # (segment, abort time, level)
        self.checked: int | None = None  # segment whose emergency check already fired
        self.loaded_levels: set[int] = set()

    def _bw(self, history) -> float:
        samples = []
        for i, r in enumerate(history):
            samples += [(bps, dur) for pos, bps, dur in self.extra if pos == i]
            if i >= self.reset_from:
                if r.parts > 1:
                    # LL-HLS parts: hls.js samples each part, its load time minus
                    # (at most) the estimated TTFB, which takes out the server's
                    # hold before the part exists: about the active transfer time.
                    t = max(r.active_transfer_time_s or r.transfer_time_s, 0.05)
                    samples.append((r.size_bytes * 8 / t, t))
                else:
                    samples.append((r.transfer_throughput_bps, max(r.transfer_time_s, 0.05)))
        samples += [(bps, dur) for pos, bps, dur in self.extra if pos >= len(history)]
        est = dashjs_ewma(samples, fast_half_life_s=3.0, slow_half_life_s=9.0) if samples else 0.0
        return est if est > 0 else self.default_estimate

    def estimate(self, obs: Observation) -> float:
        return self._bw(obs.history)

    def _reset_estimator(self, history, default_bps: float) -> None:
        self.default_estimate = default_bps
        self.reset_from = len(history)
        self.extra = []

    @staticmethod
    def _best(bitrates, dur, ttfb, live, bw, starvation, max_starvation, bw_factor, up_factor, base,
              max_level=None) -> int:
        top = len(bitrates) - 1 if max_level is None else max_level
        for i in range(top, -1, -1):
            bitrate = bitrates[i]
            adjusted = (up_factor if i > base else bw_factor) * bw
            if adjusted < bitrate:
                continue
            fetch = ttfb + bitrate * dur / adjusted
            if live or fetch <= ttfb or fetch < starvation + max_starvation:
                return i
        return -1

    def find_best_level(self, obs, bw, starvation, max_starvation, bw_factor, up_factor, base) -> int:
        return self._best(obs.bitrates_bps, obs.segment_duration_s, _mean_ttfb(obs), obs.segments_remaining is None,
                          bw, starvation, max_starvation, bw_factor, up_factor, base)

    def decide(self, obs: Observation) -> Decision:
        self.pending = None
        q = self._decide(obs)
        self.loaded_levels.add(q)
        return Decision(q)

    def _decide(self, obs: Observation) -> int:
        if self.forced is not None:
            q, self.forced = self.forced, None
            return q
        bw = self.estimate(obs)
        starvation = obs.buffer_s / max(obs.playback_rate, 1e-6)
        if not obs.history or obs.last_quality is None:
            q = self.find_best_level(obs, bw, starvation / 2, self.max_starvation, 1.0, 1.0, base=0)
            return max(q, 0)
        base = obs.last_quality
        if starvation > 0:
            q = self.find_best_level(obs, bw, starvation, 0.0, self.bw_factor, self.bw_up_factor, base)
            if q >= 0:
                return q
        max_starv = min(obs.segment_duration_s, self.max_starvation)
        q = self.find_best_level(obs, bw, starvation, max_starv, self.bw_factor, self.bw_up_factor, base)
        if q >= 0:
            return q
        return 0 if obs.bitrates_bps[0] < obs.bitrates_bps[base] else base

    def _abort_and_switch(self, p: DownloadProgress, level: int) -> int | None:
        if level <= 0:  # hls.js only aborts to a level above 0
            return None
        rate = max(p.playback_rate, 1e-6)
        ttfb = _mean_ttfb_hist(p.history)
        lowest = self._best(p.bitrates_bps, p.segment_duration_s, ttfb, p.live, p.bitrates_bps[0], 0.0,
                            p.buffer_s / rate, 1.0, 1.0, base=p.quality, max_level=level)
        lowest = max(lowest, 0)
        self.forced = None
        self._reset_estimator(p.history, p.bitrates_bps[lowest])
        self.loaded_levels.add(lowest)
        return lowest

    def on_progress(self, p: DownloadProgress) -> int | None:
        if self.pending is not None:
            seg, when, level = self.pending
            if seg == p.segment_index and p.now_s >= when:
                self.pending = None
                return self._abort_and_switch(p, level)
            return None
        if p.quality <= 0 or not p.history or p.paused or self.checked == p.segment_index:
            return None
        rate = max(p.playback_rate, 1e-6)
        dur, bitrates = p.segment_duration_s, p.bitrates_bps
        ttfb_est = _mean_ttfb_hist(p.history)
        t_loading = p.elapsed_s
        if t_loading <= max(ttfb_est, dur / (rate * 2)):
            return None
        starvation = p.buffer_s / rate
        ttfb = p.first_byte_s - p.request_time_s if p.first_byte_s is not None else -1.0
        first = p.bytes_loaded > 0 and ttfb > -1
        bw_est = self._bw(p.history)
        expected = max(p.bytes_loaded, round(dur * bitrates[p.quality] / 8))
        t_stream = t_loading - ttfb if first else t_loading
        if t_stream < 0.001 and first:
            t_stream = min(t_loading, p.bytes_loaded * 8 / bw_est)
        load_rate = p.bytes_loaded / t_stream if first else 0.0  # bytes/s
        frag_delay = (expected - p.bytes_loaded) / load_rate if load_rate else expected * 8 / bw_est + ttfb_est
        if frag_delay <= starvation:
            return None
        bwe = load_rate * 8 if load_rate else bw_est
        next_delay, level = math.inf, p.quality - 1
        while level > 0:
            needs_load = level not in self.loaded_levels or p.live
            next_delay = ttfb_est + dur * bitrates[level] / bwe + (2 * ttfb_est if needs_load else 0.0)
            if next_delay < min(starvation, dur + ttfb_est):
                break
            level -= 1
        level = max(level, 0)
        if next_delay >= frag_delay or next_delay > dur * 10:
            return None
        self.checked = p.segment_index  # the 100 ms timer stops after an emergency
        if first:
            sample_s = max(t_loading - min(ttfb_est, ttfb), 0.05)
            self.extra.append((len(p.history), p.bytes_loaded * 8 / sample_s, sample_s))
        if self._bw(p.history) * self.bw_up_factor > bitrates[level]:
            self._reset_estimator(p.history, bitrates[level])
        best = self._best(bitrates, dur, ttfb_est, p.live, bitrates[level], 0.0, starvation, 1.0, 1.0,
                          base=p.quality, max_level=level)
        if best > -1:
            level = best
        self.forced = level
        if frag_delay > next_delay * 2:
            return self._abort_and_switch(p, level)
        self.pending = (p.segment_index, p.now_s + next_delay, level)
        return None


class Shaka(ABRAlgorithm):
    """Shaka Player SimpleAbrManager and StreamingEngine (v5.3.10).

    * Estimate: two EWMAs (half-lives 2 s and 5 s, weighted by download time),
      the lower one. Samples under 16 kB are ignored; until 128 kB have been
      sampled the default estimate (1 Mbps) is used.
    * Variant choice: walking up the ladder, a variant fits when
      bitrate_i / 0.95 <= estimate <= bitrate_(i+1) / 0.85; the highest
      fitting variant wins, else the lowest.
    * Switching: re-evaluated at most every 8 s (switchInterval); the first
      good estimate allows a choice at once (minTimeToSwitch 0).
    * @2: samples come from progress events during a download (one when more
      than 100 ms and 16 kB have passed since the last, and one at the end),
      as Shaka's fetch plugin reports them, and every sample may trigger a
      switch. A switch during a download triggers StreamingEngine's abort
      check: the request is abandoned and the segment re-requested at the new
      variant if that segment (size from its bitrate) would arrive before the
      buffer runs out, or if fewer bytes than are left to load. @1 sampled
      whole segments and switched only between segments.
    Not modelled: restrictions, resolution filters, the Network Information
    API initial estimate.
    """

    name = "shaka"

    def __init__(self, default_estimate_bps: float = 1e6, upgrade_target: float = 0.85,
                 downgrade_target: float = 0.95, switch_interval_s: float = 8.0,
                 min_total_bytes: int = 128_000, min_bytes: int = 16_000, progress_samples: bool = True) -> None:
        self.default_estimate = default_estimate_bps
        self.upgrade = upgrade_target
        self.downgrade = downgrade_target
        self.switch_interval = switch_interval_s
        self.min_total_bytes = min_total_bytes
        self.min_bytes = min_bytes
        self.progress_samples = progress_samples
        self.version = "2" if progress_samples else "1"
        self.progress_interval_s = 0.025 if progress_samples else None
        self.reset()

    def reset(self) -> None:
        self.current: int | None = None
        self.last_choice_s = -math.inf
        self.startup_complete = False
        self.samples: list[tuple[float, float]] = []
        self.sampled_bytes = 0.0
        self.req: tuple[int, float] | None = None  # (segment, request time) being sampled
        self.last_event = (0.0, 0.0)  # (time, bytes) of the last progress event
        self.seen = 0  # completed downloads already sampled

    # -- @1: whole-segment samples ------------------------------------------
    def estimate(self, obs: Observation) -> tuple[float, bool]:
        if self.progress_samples:
            return self._estimate()
        samples = [(r.total_throughput_bps, r.total_time_s) for r in obs.history if r.size_bytes >= self.min_bytes]
        sampled = sum(r.size_bytes for r in obs.history if r.size_bytes >= self.min_bytes)
        if sampled < self.min_total_bytes or not samples:
            return self.default_estimate, False
        return dashjs_ewma(samples, fast_half_life_s=2.0, slow_half_life_s=5.0), True

    def choose(self, bitrates, est: float) -> int:
        chosen = 0
        for i, b in enumerate(bitrates):
            nxt = bitrates[i + 1] if i + 1 < len(bitrates) else math.inf
            if b / self.downgrade <= est <= nxt / self.upgrade:
                chosen = i
        return chosen

    # -- @2: progress samples ---------------------------------------------------
    def _estimate(self) -> tuple[float, bool]:
        if self.sampled_bytes < self.min_total_bytes or not self.samples:
            return self.default_estimate, False
        return dashjs_ewma(self.samples, fast_half_life_s=2.0, slow_half_life_s=5.0), True

    def _sample(self, dt: float, nbytes: float) -> None:
        if dt >= 0.005 and nbytes >= self.min_bytes:  # cacheLoadThreshold 5 ms; estimator's minBytes
            self.samples.append((nbytes * 8 / dt, dt))
            self.sampled_bytes += nbytes

    def _suggest(self, now: float, bitrates) -> bool:
        """SimpleAbrManager.suggestStreams_; True if the variant changed."""
        if self.current is None:
            return False
        est, good = self._estimate()
        if not self.startup_complete:
            if not good:
                return False
            self.startup_complete = True
            self.last_choice_s -= self.switch_interval  # minus minTimeToSwitch (0)
        if now - self.last_choice_s < self.switch_interval:
            return False
        chosen = self.choose(bitrates, est)
        self.last_choice_s = now
        changed = chosen != self.current
        self.current = chosen
        return changed

    def _complete(self, obs: Observation) -> None:
        """The last progress event of each finished download."""
        for r in obs.history[self.seen:]:
            end = r.request_time_s + r.total_time_s
            if self.req == (r.segment_index, r.request_time_s):
                t0, b0 = self.last_event
            else:
                t0, b0 = r.request_time_s, 0.0
            self._sample(end - t0, r.size_bytes - b0)
            self._suggest(end, obs.bitrates_bps)
        self.seen = len(obs.history)
        self.req = None

    def on_progress(self, p: DownloadProgress) -> int | None:
        if (p.segment_index, p.request_time_s) != self.req:
            self.req = (p.segment_index, p.request_time_s)
            self.last_event = (p.request_time_s, 0.0)
        t0, b0 = self.last_event
        if not (p.now_s - t0 > 0.1 and p.bytes_loaded - b0 >= self.min_bytes):
            return None
        self._sample(p.now_s - t0, p.bytes_loaded - b0)
        self.last_event = (p.now_s, p.bytes_loaded)
        if not self._suggest(p.now_s, p.bitrates_bps) or self.current == p.quality:
            return None
        # StreamingEngine.shouldAbortCurrentRequest_ (rebufferingGoal 0).
        new_size = p.segment_duration_s * p.bitrates_bps[self.current] / 8
        est, _ = self._estimate()
        if new_size * 8 / est < p.buffer_s or p.bytes_total - p.bytes_loaded > new_size:
            self.req = None
            return self.current
        return None

    def decide(self, obs: Observation) -> Decision:
        if self.progress_samples:
            if self.current is None:
                # Downloads made before the first decision (a simulator that fetches the
                # first segment itself) still feed the estimate, as their progress would.
                self._complete(obs)
                est, good = self._estimate()
                self.current = self.choose(obs.bitrates_bps, est)
                self.last_choice_s = obs.now_s
                self.startup_complete = good
            else:
                self._complete(obs)
            return Decision(self.current)
        est, good = self.estimate(obs)
        if self.current is None:
            self.current = self.choose(obs.bitrates_bps, est)
            self.last_choice_s = obs.now_s
            self.startup_complete = good
        elif good and not self.startup_complete:
            self.startup_complete = True
            self.current = self.choose(obs.bitrates_bps, est)
            self.last_choice_s = obs.now_s
        elif good and obs.now_s - self.last_choice_s >= self.switch_interval:
            self.current = self.choose(obs.bitrates_bps, est)
            self.last_choice_s = obs.now_s
        return Decision(self.current)


class ExoPlayer(ABRAlgorithm):
    """ExoPlayer / Media3 AdaptiveTrackSelection with DefaultBandwidthMeter.

    * Estimate: weighted median (weight sqrt(bytes), last 2000 units of
      weight) of per-download throughput; 1 Mbps until 2 s of transfer time or
      512 KiB have been seen.
    * Allocated bandwidth: estimate x 0.7, scaled by the share of a segment's
      duration left after TTFB. Ideal track: highest bitrate within it.
    * Buffer gates: an increase waits until 10 s are buffered (live: at most
      75% of the buffer available to the live edge); a decrease is skipped
      while 25 s or more are buffered.
    Not modelled: replacing already-buffered lower-quality chunks
    (evaluateQueueSize), network-type/country initial estimates.
    """

    name = "exoplayer"
    version = "1"

    def __init__(self, bandwidth_fraction: float = 0.7, min_increase_s: float = 10.0,
                 max_decrease_s: float = 25.0, initial_estimate_bps: float = 1e6,
                 max_weight: float = 2000.0) -> None:
        self.fraction = bandwidth_fraction
        self.min_increase = min_increase_s
        self.max_decrease = max_decrease_s
        self.initial = initial_estimate_bps
        self.max_weight = max_weight

    def estimate(self, obs: Observation) -> float:
        hist = obs.history
        elapsed = sum(r.transfer_time_s for r in hist)
        nbytes = sum(r.size_bytes for r in hist)
        if not hist or (elapsed < 2.0 and nbytes < 512 * 1024):
            return self.initial
        samples, weight = [], 0.0
        for r in reversed(hist):  # newest first, keep the last max_weight of weight
            w = math.sqrt(r.size_bytes)
            w = min(w, self.max_weight - weight)
            if w <= 0:
                break
            samples.append((r.transfer_throughput_bps, w))
            weight += w
        samples.sort()
        acc = 0.0
        for value, w in samples:
            acc += w
            if acc >= 0.5 * weight:
                return value
        return samples[-1][0]

    def decide(self, obs: Observation) -> Decision:
        rate = max(obs.playback_rate, 1e-6)
        dur = obs.segment_duration_s
        ttfb = obs.history[-1].ttfb_s if obs.history else 0.0
        allocated = self.estimate(obs) * self.fraction * max(dur / rate - ttfb, 0.0) / dur
        ideal = 0
        for i, b in enumerate(obs.bitrates_bps):
            if b <= allocated:
                ideal = i
        prev = obs.last_quality
        if prev is None or ideal == prev:
            return Decision(ideal)
        min_inc = self.min_increase
        if obs.live_latency_s is not None:
            min_inc = min(0.75 * max(obs.live_latency_s - dur, 0.0), self.min_increase)
        if ideal > prev and obs.buffer_s < min_inc:
            return Decision(prev)
        if ideal < prev and obs.buffer_s >= self.max_decrease:
            return Decision(prev)
        return Decision(ideal)
