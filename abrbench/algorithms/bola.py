"""BOLA (Spiteri, Urgaonkar, Sitaraman, INFOCOM 2016), parameterised as in
dash.js BolaRule.js (development branch, read 2026-12-21).

Utilities are log bitrates normalised so the lowest is 1:
    u_i = ln(b_i) - ln(b_0) + 1
The buffer target is max(buffer_time_default, 10 + 2 * number_of_levels) s, and
    gp = (u_top - 1) / (target / 10 - 1),   Vp = 10 / gp
Each decision picks the level with the highest score
    (Vp * (u_i - 1 + gp) - buffer) / b_i
with ties going to the higher level.

Options reproduce the dash.js additions:
* ``startup_throughput``: until the buffer holds one segment, choose by
  throughput instead (dash.js startup state).
* ``bola_o``: never switch *up* above the level the throughput estimate can
  sustain (dash.js steady-state "BOLA-O" check). It never forces a down-switch.

* ``sabre_params=(buffer_s, gp)``: use the parameterisation of the BOLA
  authors' simulator Sabre (Spiteri et al., MMSys 2018) instead of dash.js's:
  gp as given (Sabre default 5) and Vp = (buffer_s - segment) / (u_top + gp)
  with utilities ln(b_i / b_0). Used to reproduce Sabre's published runs.

Not modelled: dash.js's placeholder buffer (which keeps pauses and waits from
changing decisions) and its download delay when the buffer is above the level
needed for the chosen quality. The simulator's 60 s buffer cap does the waiting.
"""

from __future__ import annotations

import math

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.algorithms.estimators import dashjs_ewma
from abrbench.types import Decision, Observation, PlaybackMode

MINIMUM_BUFFER_S = 10.0
MINIMUM_BUFFER_PER_BITRATE_LEVEL_S = 2.0


def bola_parameters(bitrates_bps, buffer_time_default_s: float = 18.0):
    """Return (utilities, gp, Vp) for a bitrate ladder, as dash.js computes them."""
    u0 = math.log(bitrates_bps[0])
    utilities = [math.log(b) - u0 + 1 for b in bitrates_bps]
    target = max(buffer_time_default_s,
                 MINIMUM_BUFFER_S + MINIMUM_BUFFER_PER_BITRATE_LEVEL_S * len(bitrates_bps))
    gp = (utilities[-1] - 1) / (target / MINIMUM_BUFFER_S - 1)
    vp = MINIMUM_BUFFER_S / gp
    return utilities, gp, vp


def quality_for_throughput(bitrates_bps, throughput_bps: float) -> int:
    """Highest level whose bitrate fits the throughput, else the lowest
    (dash.js getOptimalRepresentationForBitrate)."""
    quality = 0
    for q, b in enumerate(bitrates_bps):
        if b <= throughput_bps:
            quality = q
    return quality


def dashjs_samples(obs: Observation) -> list[tuple[float, float]]:
    """dash.js throughput samples: first byte to last byte (transfer time only).
    In low-latency mode dash.js times the chunks themselves, so idle time
    between chunks is excluded (active transfer time)."""
    if obs.mode == PlaybackMode.LL_LIVE:
        return [(r.active_throughput_bps, r.active_transfer_time_s or r.transfer_time_s) for r in obs.history]
    return [(r.transfer_throughput_bps, r.transfer_time_s) for r in obs.history]


def dashjs_safe_throughput(obs: Observation, safety: float = 0.9) -> float:
    """dash.js getSafeAverageThroughput: EWMA estimate x bandwidthSafetyFactor."""
    return dashjs_ewma(dashjs_samples(obs)) * safety


class BOLA(ABRAlgorithm):
    name = "bola"
    version = "1"

    def __init__(self, buffer_time_default_s: float = 18.0,
                 startup_throughput: bool = False, bola_o: bool = False,
                 sabre_params: tuple[float, float] | None = None) -> None:
        self.buffer_time_default_s = buffer_time_default_s
        self.startup_throughput = startup_throughput
        self.bola_o = bola_o
        self.sabre_params = sabre_params

    def buffer_quality(self, obs: Observation) -> int:
        rates = obs.bitrates_bps
        utilities, gp, vp = bola_parameters(rates, self.buffer_time_default_s)
        if self.sabre_params is not None:
            buffer_s, gp = self.sabre_params
            vp = (buffer_s - obs.segment_duration_s) / (utilities[-1] - 1 + gp)
        best_q, best_score = 0, -math.inf
        for q, (u, b) in enumerate(zip(utilities, rates)):
            score = (vp * (u - 1 + gp) - obs.buffer_s) / b
            if score >= best_score:
                best_q, best_score = q, score
        return best_q

    def decide(self, obs: Observation) -> Decision:
        if len(obs.bitrates_bps) == 1:
            return Decision(0)
        if self.startup_throughput and obs.buffer_s < obs.segment_duration_s:
            return Decision(quality_for_throughput(obs.bitrates_bps, dashjs_safe_throughput(obs)))
        q = self.buffer_quality(obs)
        if self.bola_o and obs.last_quality is not None:
            q_tput = quality_for_throughput(obs.bitrates_bps, dashjs_safe_throughput(obs))
            if q > obs.last_quality and q > q_tput:
                q = max(q_tput, obs.last_quality)
        return Decision(q)
