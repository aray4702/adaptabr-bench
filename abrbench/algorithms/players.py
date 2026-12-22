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
from abrbench.types import Decision, Observation


def _mean_ttfb(obs: Observation, n: int = 5) -> float:
    recent = obs.history[-n:]
    return sum(r.ttfb_s for r in recent) / len(recent) if recent else 0.0


class HlsJs(ABRAlgorithm):
    """hls.js AbrController (getNextABRAutoLevel / findBestLevel).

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
    Not modelled: emergency abandonment of a slow download, codec/resolution
    filters, the startup codec tier logic.
    """

    name = "hlsjs"
    version = "1"

    def __init__(self, bw_factor: float = 0.95, bw_up_factor: float = 0.7,
                 max_starvation_delay_s: float = 4.0, default_estimate_bps: float = 5e5) -> None:
        self.bw_factor = bw_factor
        self.bw_up_factor = bw_up_factor
        self.max_starvation = max_starvation_delay_s
        self.default_estimate = default_estimate_bps

    def estimate(self, obs: Observation) -> float:
        samples = [(r.transfer_throughput_bps, max(r.transfer_time_s, 0.05)) for r in obs.history]
        est = dashjs_ewma(samples, fast_half_life_s=3.0, slow_half_life_s=9.0)
        return est if est > 0 else self.default_estimate

    def find_best_level(self, obs, bw, starvation, max_starvation, bw_factor, up_factor, base) -> int:
        ttfb = _mean_ttfb(obs)
        live = obs.segments_remaining is None
        for i in range(len(obs.bitrates_bps) - 1, -1, -1):
            bitrate = obs.bitrates_bps[i]
            adjusted = (up_factor if i > base else bw_factor) * bw
            if adjusted < bitrate:
                continue
            fetch = ttfb + bitrate * obs.segment_duration_s / adjusted
            if live or fetch <= ttfb or fetch < starvation + max_starvation:
                return i
        return -1

    def decide(self, obs: Observation) -> Decision:
        bw = self.estimate(obs)
        starvation = obs.buffer_s / max(obs.playback_rate, 1e-6)
        if not obs.history or obs.last_quality is None:
            q = self.find_best_level(obs, bw, starvation / 2, self.max_starvation, 1.0, 1.0, base=0)
            return Decision(max(q, 0))
        base = obs.last_quality
        if starvation > 0:
            q = self.find_best_level(obs, bw, starvation, 0.0, self.bw_factor, self.bw_up_factor, base)
            if q >= 0:
                return Decision(q)
        max_starv = min(obs.segment_duration_s, self.max_starvation)
        q = self.find_best_level(obs, bw, starvation, max_starv, self.bw_factor, self.bw_up_factor, base)
        if q >= 0:
            return Decision(q)
        return Decision(0 if obs.bitrates_bps[0] < obs.bitrates_bps[base] else base)


class Shaka(ABRAlgorithm):
    """Shaka Player SimpleAbrManager.

    * Estimate: two EWMAs (half-lives 2 s and 5 s, weighted by download time),
      the lower one. Samples under 16 kB are ignored; until 128 kB have been
      sampled the default estimate (1 Mbps) is used.
    * Variant choice: walking up the ladder, a variant fits when
      bitrate_i / 0.95 <= estimate <= bitrate_(i+1) / 0.85; the highest
      fitting variant wins, else the lowest.
    * Switching: re-evaluated at most every 8 s (switchInterval); the first
      good estimate triggers an immediate choice.
    Not modelled: restrictions, resolution filters, the Network Information
    API initial estimate.
    """

    name = "shaka"
    version = "1"

    def __init__(self, default_estimate_bps: float = 1e6, upgrade_target: float = 0.85,
                 downgrade_target: float = 0.95, switch_interval_s: float = 8.0,
                 min_total_bytes: int = 128_000, min_bytes: int = 16_000) -> None:
        self.default_estimate = default_estimate_bps
        self.upgrade = upgrade_target
        self.downgrade = downgrade_target
        self.switch_interval = switch_interval_s
        self.min_total_bytes = min_total_bytes
        self.min_bytes = min_bytes
        self.reset()

    def reset(self) -> None:
        self.current: int | None = None
        self.last_choice_s = -math.inf
        self.startup_complete = False

    def estimate(self, obs: Observation) -> tuple[float, bool]:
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

    def decide(self, obs: Observation) -> Decision:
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
