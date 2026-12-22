# Results: VOD, chunk-level simulation

Six ABR algorithms on four bandwidth scenarios, 780 sessions in total. These
are first results from a simplified simulator (see *Limits* below), not claims
about how the algorithms behave in real players.

![QoE, bitrate, stall time and switches per scenario](results/mvp_chart.png)

Exact values, 95% confidence intervals and every paired comparison are in
[results/mvp_summary.md](results/mvp_summary.md). Raw per-session rows are in
[results/mvp.csv](results/mvp.csv).

## Setup

| | |
|---|---|
| Video | 48 segments × 4 s; ladder 300 / 750 / 1200 / 1850 / 2850 / 4300 kbps; synthetic VBR sizes |
| Player | Playback starts at 4 s of buffer; buffer capped at 60 s |
| Network | Bandwidth trace + 80 ms RTT; HTTP/1.1 keep-alive with a 2-RTT handshake on the first request; every CDN request hits |
| Scenarios | `step_drop`, `oscillation`, `markov`: synthetic, 30 seeded instances each. `belgium_4g`: 40 real 4G/LTE logs from Ghent, bandwidth scaled ×0.1 ([why](data/belgium_4g/README.md)) |
| QoE | Sum of segment bitrates (Mbps) − 4.3 × total stall time (s) − 4.3 × startup delay (s) − sum of \|bitrate change\| between segments (Mbps), divided by the number of segments (the Pensieve / MPC linear form) |
| Statistics | Means with 95% bootstrap intervals (2,000 resamples). Algorithms run on the same trace instances and seeds, so comparisons use paired differences |

## Algorithms

| Label | Type | What it is |
|---|---|---|
| `throughput@1` | Throughput | Harmonic mean of the last 5 downloads × 0.9 |
| `bba-pensieve@1` | Buffer | Pensieve's simplified BBA: buffer 5–15 s mapped evenly onto quality levels; no hysteresis |
| `bba0@1` | Buffer | BBA-0 as published: rate map linear in kbps, with hysteresis (switch only when the map crosses the next bitrate) |
| `bola@1` | Buffer | BOLA-BASIC with the dash.js parameters (log utilities, 22 s target for 6 levels) |
| `robust_mpc@1` | Hybrid | RobustMPC: 5-segment lookahead; throughput prediction discounted by recent error |
| `dashjs-dynamic@2` | Hybrid | dash.js default logic: throughput rule (EWMA × 0.9) until the buffer reaches 12 s, then BOLA with dash.js's startup state and BOLA-O check; back to throughput below 6 s. Capped by InsufficientBufferRule (average throughput × 0.7 × buffer ÷ segment duration, from the 3rd segment on) |

All run inside the same guard (fall back to BBA on error, invalid output or
over-budget decision); no fallbacks occurred. RobustMPC takes about 3.4 ms per
decision; the others under 0.1 ms.

## Results

Mean QoE per segment (higher is better). **Bold** is the best mean in the
scenario; algorithms whose difference from the best is not significant at 95%
are marked "≈".

| Scenario | throughput | bba-pensieve | bba0 | bola | robust_mpc | dashjs-dynamic |
|---|---|---|---|---|---|---|
| step_drop | 2.150 | 2.459 ≈ | **2.491** | 2.486 ≈ | 2.310 | 1.992 |
| oscillation | 1.638 | 1.348 | 1.739 ≈ | 1.352 | **1.778** | 1.740 ≈ |
| markov | 1.268 | 1.538 ≈ | 1.423 | 1.517 | **1.644** | 1.383 |
| belgium_4g | 1.865 | 2.071 | 2.251 | 2.052 | **2.355** | 2.154 ≈ |

| Scenario | Metric | throughput | bba-pensieve | bba0 | bola | robust_mpc | dashjs-dynamic |
|---|---|---|---|---|---|---|---|
| oscillation | Switches | 12.0 | 33.0 | 21.8 | 34.1 | 13.8 | **7.8** |
| oscillation | Stall time (s) | 0.09 | 0.14 | 0.40 | **0.00** | 0.20 | 1.66 |
| belgium_4g | Switches | 9.4 | 21.4 | 12.3 | 21.0 | 8.7 | **6.1** |
| belgium_4g | Bitrate (kbps) | 2191 | 2869 | **2914** | 2846 | 2862 | 2418 |

## Findings

1. **No single algorithm wins everywhere.** Under the default (linear) QoE,
   RobustMPC has the best mean in three of four scenarios; buffer-based
   algorithms win on `step_drop`, where a fast reaction to a large drop matters
   less than keeping bitrate high. How far this holds under other QoE weights
   is finding 7.

2. **BOLA behaves like the simple BBA here.** On every scenario its QoE is
   within the noise of `bba-pensieve` (paired differences −0.03 to +0.02, none
   significant), including the same heavy switching on `oscillation` (34 per
   session). With a 22 s target, BOLA's levels are spread over a buffer range
   similar to BBA's, so on these traces the two make similar choices.

3. **The dash.js hybrid trades bitrate for stability.** It switches the least in
   every scenario (6–8 per session, against 9–34 for the others), mainly
   through the BOLA-O check, which blocks up-switches the throughput estimate
   cannot sustain. Its cost is lower bitrate: 190–670 kbps below BOLA,
   depending on the scenario. On real 4G it ties RobustMPC (difference +0.20,
   interval −0.07 to +0.40) and beats the plain throughput rule by 0.29.

4. **InsufficientBufferRule reduces the dash.js hybrid's stalls, but not its
   startup stall.** Adding the rule (`@1` → `@2`) cut mean stall time by 18–48%
   (oscillation 2.27 → 1.66 s, markov 1.63 → 0.84 s) and raised QoE slightly
   in three of four scenarios. Most of the remaining oscillation stall (1.3 s)
   is still at startup: after one segment the hybrid jumps to level 3–4 with
   only 4 s of buffer, and the rule does not act until two segments have been
   appended (its `segmentIgnoreCount`). The jump happens because dash.js
   measures throughput from first byte to last byte, so the connection setup
   that makes the first sample look slow for the other rules is not counted.
   Real dash.js may start differently (initial-bitrate settings are not
   modelled), so this is a candidate for checking against a real player.

5. **Hysteresis cuts switching but costs stalls with a short buffer.** BBA-0
   switches 25–45% less than `bba-pensieve` but stalls more. An ablation
   (hysteresis alone, rate map alone) shows both of its changes add stalls
   with a 5 s reservoir; the paper's design assumed a far larger buffer.

6. **Stall time on real 4G is dominated by one trace.** `train_0003` (a long
   outage) accounts for most of the stall time of every buffer-based
   algorithm, which is why those intervals are wide.

7. **The top group mostly holds across QoE weights; the order below it does
   not.** Each session is also scored with the Pensieve paper's other two QoE
   variants: *log* (diminishing returns for higher bitrate, stalls ×2.66) and
   *hd* (HD levels weighted heavily, stalls ×8).
   - In 11 of 12 scenario × weighting cases, the default (linear) winner is
     still best or tied for best. The exception is `oscillation` under *hd*,
     where the dash.js hybrid beats RobustMPC outright.
   - Rank correlation with the linear ranking (Kendall τ) is +0.33 to +0.73
     for *log* and +0.60 to +1.00 for *hd*. *Log* favours conservative
     algorithms (the dash.js hybrid ranks 1st on two scenarios); *hd* rewards
     reaching the top levels.
   - The most weight-sensitive algorithm is BBA-0: on `markov` it ranks 4th,
     6th and 1st under lin, log and hd.
   - So "RobustMPC is best in three of four scenarios" is true only under
     the linear QoE. A weighting-robust statement: RobustMPC is best or tied
     for best in 8 of the 12 cases, and never on `step_drop`.

   Full tables: the "QoE weight sensitivity" section of
   [results/mvp_summary.md](results/mvp_summary.md).

## Limits

- **Chunk-level only:** no packet loss, TCP dynamics or HTTP/3; CDN always hits.
- **One video and one ladder,** VOD only; no user events (seeks, pauses).
- **dash.js is partial:** throughput, BOLA, BOLA-O, the 12 s / 6 s switch and
  InsufficientBufferRule are from its source; placeholder buffer, download
  delay, SwitchHistoryRule, request abandonment and initial-bitrate settings
  are not modelled. All rules are assumed to share one priority. The EWMA
  update formula is from an older dash.js version and still needs checking.
- **Scaled real traces:** the 4G logs are scaled ×0.1 to fit the ladder, so they
  show 4G dynamics at lower speeds, not 4G as measured.
- **Three QoE weightings, all from one paper.** The *log* and *hd* constants
  (2.66, 8 and the 1/2/3/12/15/20 HD utilities) are as recalled from the
  Pensieve paper and still need checking.

## Reproduce

```sh
.venv/bin/python -m abrbench.run_mvp   # about 20 s; rewrites results/
```

Results are deterministic apart from the decision-latency columns.
