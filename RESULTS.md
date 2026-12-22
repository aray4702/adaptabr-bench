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
| `dashjs-dynamic@1` | Hybrid | dash.js default logic: throughput rule (EWMA × 0.9) until the buffer reaches 12 s, then BOLA with dash.js's startup state and BOLA-O check; back to throughput below 6 s |

All run inside the same guard (fall back to BBA on error, invalid output or
over-budget decision); no fallbacks occurred. RobustMPC takes about 3.4 ms per
decision; the others under 0.1 ms.

## Results

Mean QoE per segment (higher is better). **Bold** is the best mean in the
scenario; algorithms whose difference from the best is not significant at 95%
are marked "≈".

| Scenario | throughput | bba-pensieve | bba0 | bola | robust_mpc | dashjs-dynamic |
|---|---|---|---|---|---|---|
| step_drop | 2.150 | 2.459 ≈ | **2.491** | 2.486 ≈ | 2.310 | 1.999 |
| oscillation | 1.638 | 1.348 | 1.739 ≈ | 1.352 | **1.778** | 1.708 ≈ |
| markov | 1.268 | 1.538 ≈ | 1.423 | 1.517 | **1.644** | 1.305 |
| belgium_4g | 1.865 | 2.071 | 2.251 | 2.052 | **2.355** | 2.146 ≈ |

| Scenario | Metric | throughput | bba-pensieve | bba0 | bola | robust_mpc | dashjs-dynamic |
|---|---|---|---|---|---|---|---|
| oscillation | Switches | 12.0 | 33.0 | 21.8 | 34.1 | 13.8 | **7.2** |
| oscillation | Stall time (s) | 0.09 | 0.14 | 0.40 | **0.00** | 0.20 | 2.27 |
| belgium_4g | Switches | 9.4 | 21.4 | 12.3 | 21.0 | 8.7 | **6.2** |
| belgium_4g | Bitrate (kbps) | 2191 | 2869 | **2914** | 2846 | 2862 | 2420 |

## Findings

1. **No single algorithm wins everywhere.** RobustMPC has the best mean in three
   of four scenarios; buffer-based algorithms win on `step_drop`, where a fast
   reaction to a large drop matters less than keeping bitrate high.

2. **BOLA behaves like the simple BBA here.** On every scenario its QoE is
   within the noise of `bba-pensieve` (paired differences −0.03 to +0.02, none
   significant), including the same heavy switching on `oscillation` (34 per
   session). With a 22 s target, BOLA's levels are spread over a buffer range
   similar to BBA's, so on these traces the two make similar choices.

3. **The dash.js hybrid trades bitrate for stability.** It switches the least in
   every scenario (6–7 per session, against 9–34 for the others), mainly
   through the BOLA-O check, which blocks up-switches the throughput estimate
   cannot sustain. Its cost is lower bitrate (about 400–450 kbps below BOLA).
   On real 4G it ties RobustMPC (difference +0.21, interval −0.06 to +0.41) and
   beats the plain throughput rule by 0.28.

4. **The dash.js hybrid's oscillation stalls come from startup.** About 1.7 s of
   its 2.3 s mean stall time happens in the first 6 segments: after one
   segment it jumps to level 3–4 with only 4 s of buffer. Two causes:
   - dash.js measures throughput from first byte to last byte, so the
     connection setup that makes the first sample look slow in the other
     rules is not counted;
   - dash.js's InsufficientBufferRule, which caps quality when the buffer is
     low, is not modelled yet.

   This is likely a simulator gap, not dash.js behaviour; adding
   InsufficientBufferRule is the next step for this algorithm.

5. **Hysteresis cuts switching but costs stalls with a short buffer.** BBA-0
   switches 25–45% less than `bba-pensieve` but stalls more. An ablation
   (hysteresis alone, rate map alone) shows both of its changes add stalls
   with a 5 s reservoir; the paper's design assumed a far larger buffer.

6. **Stall time on real 4G is dominated by one trace.** `train_0003` (a long
   outage) accounts for most of the stall time of every buffer-based
   algorithm, which is why those intervals are wide.

## Limits

- **Chunk-level only:** no packet loss, TCP dynamics or HTTP/3; CDN always hits.
- **One video and one ladder,** VOD only; no user events (seeks, pauses).
- **dash.js is partial:** throughput, BOLA, BOLA-O and the 12 s / 6 s switch are
  from its source; placeholder buffer, download delay, InsufficientBufferRule,
  SwitchHistoryRule and request abandonment are not modelled. The EWMA update
  formula is from an older dash.js version and still needs checking.
- **Scaled real traces:** the 4G logs are scaled ×0.1 to fit the ladder, so they
  show 4G dynamics at lower speeds, not 4G as measured.
- **One QoE weighting.** The plan calls for repeating the ranking with other
  weights; not done yet.

## Reproduce

```sh
.venv/bin/python -m abrbench.run_mvp   # about 20 s; rewrites results/
```

Results are deterministic apart from the decision-latency columns.
