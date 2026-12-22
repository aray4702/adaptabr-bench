# Results

All results come from the chunk-level simulator. They are not claims about how
the algorithms behave in real players (see *Limits*). How each algorithm works and
how the learned ones are trained is in [ALGORITHMS.md](ALGORITHMS.md).

- **[Part 1: VOD baseline](#part-1-vod-baseline):** six algorithms, four
  bandwidth scenarios, 30 seeds or 40 real traces each (780 sessions).
- **[Part 2: test matrix](#part-2-test-matrix):** nine algorithms across the
  five dimensions of the plan: playback mode, network, CDN, protocol and user
  behaviour (24,732 sessions).
- **[Part 3: learned algorithms](#part-3-learned-algorithms):** a Fugu-style
  hybrid and a Pensieve-style policy, trained on one part of the scenarios and
  tested on the rest, including network types, CDN conditions and protocols
  they never saw (30,228 sessions with all 11 algorithms), plus a
  [check across 5 training seeds](#training-seeds).
- **[Per-trace diagnosis](#per-trace-diagnosis-train_0003)** of the trace
  behind most of the 4G stall time.
- **[Do the results follow published trends?](#do-the-results-follow-published-trends)**

# Part 1: VOD baseline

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

# Part 2: test matrix

Nine hand-designed algorithms on the reduced test plan from Section 3 of
[project.md](project.md): 916 cases × 3 seeds = 2,748 scenario instances,
about 2.5 minutes on 8 cores.

The matrix now also runs the two learned algorithms of Part 3 (they appear in
the charts below). The numbers in this part are for the nine hand-designed
algorithms: ranks among those nine, and CDN and protocol averages over them.
Adding the learned algorithms did not change any of them.

![Mean rank per algorithm by mode, network category and behaviour](results/matrix_ranks.png)

![QoE change from CDN conditions and protocol setups](results/matrix_cdn_protocol.png)

Every table behind these charts, with 95% intervals, is in
[results/matrix_summary.md](results/matrix_summary.md); raw rows are in
`results/matrix.csv`.

## What the matrix covers

| Dimension | Levels |
|---|---|
| Playback mode | VOD (4 s segments); live (4 s segments, 1 s encoder delay, 12 s target latency); low-latency live (2 s segments sent as 4 chunks, 0.5 s encoder delay, 3 s target, playback-rate catch-up of up to ±10%, jump to the live edge beyond 7 s) |
| Network (24) | Dynamic bandwidth (step drop and rise, oscillation, Markov, ramp, real 4G); congestion (competing flow, bufferbloat); outages (short, long, recurring); loss (1%, 3%, bursty); 5% reordering; RTT (200 ms, jitter); long RTT (GEO and LEO satellite, long haul); handover (LTE→Wi-Fi, Wi-Fi→LTE, mmWave blockage); GEO + 1% loss |
| CDN (12) | All hits (default); low hit rate, cold cache, cold top quality, tiered shield, slow origin, overloaded edge, node failure, 5xx errors; live: segment not yet at the edge, with and without a slow origin; low-latency: edge without chunked transfer |
| Protocol (7) | HTTP/1.1 keep-alive with Cubic (default); no keep-alive; TLS 1.2; BBR; HTTP/3; HTTP/3 with BBR; HTTP/3 with UDP blocked (falls back to TCP) |
| User behaviour (12) | VOD: continuous, occasional seeks, repeated seeks, 90 s pause, short-video swiping. Live: continuous, 30 s pause, seeking back 60 s in the DVR window, channel switching. Low-latency: continuous, 5 s pause then catch-up, channel switching |

The core part crosses every behaviour with every network, using the default
CDN and protocol. The CDN part crosses CDN conditions with 4 networks, and the
protocol part crosses protocols with the 11 networks where the protocol
matters, both with 2 behaviours per mode. Comparisons with the default CDN or
protocol are paired: same case, seed and algorithm.

New algorithms in this part, reimplemented from each player's source:

| Label | Player | Core of the rule |
|---|---|---|
| `hlsjs@1` | hls.js | EWMA of throughput (3 s / 9 s half-lives); highest level whose fetch finishes before the buffer runs out, × 0.95 (× 0.7 to switch up) |
| `shaka@1` | Shaka Player | EWMA (2 s / 5 s); keeps a level while the estimate stays inside its band (÷ 0.95 to × 0.85 of the next); re-decides at most every 8 s |
| `exoplayer@1` | ExoPlayer | Sliding weighted median of throughput × 0.7; switches up only with 10 s of buffer and never switches down with 25 s or more |

## Findings

1. **The best algorithm depends on the playback mode.**

   | Mode | Best mean rank (of 9) | Next |
   |---|---|---|
   | VOD | RobustMPC 2.1 | BBA-0 2.2 |
   | Live | RobustMPC 2.1 | BBA-0 3.4 |
   | Low-latency live | dash.js hybrid 2.1 | hls.js 3.0 |

   In low-latency live, every algorithm that measures a segment from request
   to last byte sees the idle gaps between chunks as slow throughput, and
   falls to the lowest quality. The dash.js hybrid times only the active
   transfer of each chunk, as dash.js does in low-latency mode, so it is the
   only one that keeps a normal bitrate (mean QoE +0.47 against −0.22 to
   −0.54 for the rest).

2. **In VOD, BBA-0 matches RobustMPC overall but wins different conditions.**
   BBA-0 ranks best on dynamic bandwidth, congestion and handover; RobustMPC
   on outages, loss, reordering and long RTT.

3. **Seeks and joins favour buffer-based logic.** After a seek, channel switch
   or new short video, the buffer-based algorithms and RobustMPC start at a
   low quality: seek latency is about 1 s. The throughput-driven rules
   (throughput, dash.js, hls.js, Shaka, ExoPlayer) reuse the throughput they
   measured before the seek and pick a high first segment: 2.8–4.0 s.

4. **A pause misleads buffer-based logic.** With a 90 s pause, BBA, BBA-0 and
   BOLA stall 5.7–7.7 s per session against under 1.4 s for every
   throughput-driven rule. The pause doesn't add stalls for BBA (6.5 s with
   it, 6.7 s without); it removes them for the others (throughput: 4.3 s →
   0.9 s). Most of the gap comes from two networks. On `geo_loss_1pct` the
   link carries about 0.24 Mbps, below the lowest 300 kbps quality:
   - Without a pause, every algorithm sits at 300 kbps and stalls 82.6 s.
   - During the pause, the buffer fills because playback stopped, not
     because the network got faster. Buffer-based logic reads the full
     buffer as spare capacity and climbs to 435–464 kbps, which the link
     can't carry. Stalls rise to 107–131 s.
   - The throughput rule and hls.js stay at 300 kbps and spend the extra
     buffer covering the slow link: 9.6 s.

   `loss_bursty` shows the same pattern in a milder form. Buffer level
   is a good capacity signal only while playback is running.

5. **The three industry players rank low in VOD (6.8–7.0 of 9) under the
   linear QoE.** They choose lower bitrates and avoid stalls. That trade
   costs more QoE under weights that favour bitrate, so the ranking depends
   on the weighting as much as on the logic.

6. **Origin and edge load matter much more than hit rate.** In VOD, a slow
   origin costs −0.32 QoE and an overloaded edge −0.36, but a low hit rate
   only −0.04, because a miss adds about 100–150 ms to a 4 s segment. In
   low-latency live, an edge without chunked transfer costs −0.63 on average
   and −2.1 for the dash.js hybrid. It holds each request until the whole
   segment exists, which removes the chunk timing the hybrid relies on.

7. **Protocol: connection reuse matters, HTTP/3 barely does here.** No
   keep-alive costs −0.24 in VOD and −0.42 in low-latency live. HTTP/3 is
   within noise in VOD (−0.008, interval −0.033 to +0.014) and gains
   only 0 to +0.17 even on handover and satellite networks, because a handover
   here costs only one reconnect. BBR gains +0.48 in VOD, but that comes
   from the model: Cubic is capped by the Mathis loss formula and BBR is not
   (see *Limits*).

8. **Live latency and catch-up.** Standard live runs at about 16–17 s mean
   latency (target 12 s; no catch-up). In low-latency live, the catch-up
   controller keeps latency within about 0.22 s of the 3 s target, and a
   5 s pause causes about 1.9 jumps to the live edge per session.

# Part 3: learned algorithms

Two learned algorithms, trained in the simulator on a training split and
tested on the same matrix as Part 2.

| Label | Kind | What it is |
|---|---|---|
| `fugu_lite@1` | Hybrid (learned + rule) | In the style of Fugu (Puffer project). A neural network predicts, for a segment of a given size, a probability distribution over its download time (21 bins) from the last 8 downloads. A 5-segment MPC then maximises *expected* QoE under that distribution |
| `pensieve@1` | Pure learned | In the style of Pensieve. A policy network maps the player state (buffer, recent throughput and download times, next segment sizes, mode, live latency) straight to a quality. Trained by reinforcement learning (PPO), with the bench's linear QoE as reward |

Both run with NumPy at test time (`models/*.npz`, about 90 KB each). Median
decision time: Fugu-lite 0.7–0.9 ms, Pensieve 0.03 ms, RobustMPC 6–8 ms.

## Training split

Defined in `abrbench/splits.py`. The test matrix uses seeds 0–2, and the
learned algorithms never see them.

- **Seen network types** (training used other seeds of these): dynamic
  bandwidth, congestion, outages, RTT. Real 4G is split by log: 30 for
  training, 4 for validation, 6 for testing (the matrix uses 3 of the 6).
- **Unseen network types:** loss, reordering, long RTT (satellite, long
  haul), handover, and GEO satellite with loss.
- **Unseen conditions:** every CDN condition other than all hits, and every
  protocol other than HTTP/1.1 keep-alive.

Training cost on 8 cores: Fugu-lite about 1 minute (227,000 simulated
downloads from 3,744 sessions played by four different ABR rules), Pensieve
about 3 minutes (3,000 PPO iterations × 64 sessions). The best checkpoint was
picked on the validation split. Details:
[results/fugu_predictor.md](results/fugu_predictor.md) and
[results/pensieve_training.md](results/pensieve_training.md).

## Is the learned predictor better?

Median error predicting download time, on held-out sessions:

| | Learned (Fugu-lite) | Harmonic mean of the last 5 (RobustMPC's input) |
|---|---|---|
| Seen network types | **9.8%** | 13.2% |
| Unseen network types | 11.1% | **10.3%** |

The learned predictor beats the simple rule on familiar networks and falls
behind it on unfamiliar ones.

## Results

Mean rank within each instance, among all 11 algorithms (1 = best), split by
whether the network type was seen in training. The full table is in
[results/matrix_summary.md](results/matrix_summary.md).

| Algorithm | VOD seen | VOD unseen | Live seen | Live unseen | Low-latency seen | Low-latency unseen |
|---|---|---|---|---|---|---|
| robust_mpc | 3.0 | **3.0** | 3.3 | **3.1** | 7.4 | 7.0 |
| bba0 | 3.2 | 3.6 | 4.6 | 5.3 | 8.6 | 7.7 |
| dashjs-dynamic | 7.8 | 7.4 | 6.3 | 5.2 | 2.6 | 3.6 |
| fugu_lite | **2.2** | 3.9 | **1.9** | 4.2 | 4.0 | 4.6 |
| pensieve | 3.6 | 5.0 | 2.7 | 5.0 | **1.3** | **3.2** |

QoE change from CDN conditions and protocols, none of which were in training
(paired against all hits and HTTP/1.1; "hand-designed" is the mean of the
other nine algorithms):

| Mode | Condition | Hand-designed | RobustMPC | Fugu-lite | Pensieve |
|---|---|---|---|---|---|
| VOD | slow origin | −0.32 | −0.33 | **−1.48** | −0.41 |
| VOD | node failure | −0.09 | −0.09 | **−0.52** | −0.08 |
| VOD | no keep-alive | −0.24 | −0.22 | **−1.25** | −0.12 |
| Live | slow origin | −0.19 | −0.29 | **−1.44** | −0.39 |
| Low-latency | slow origin | −0.21 | −0.08 | **−1.84** | **−1.34** |
| Low-latency | edge without chunked transfer | −0.63 | −0.25 | **−4.73** | **−3.24** |
| Low-latency | no keep-alive | −0.42 | −0.24 | **−1.18** | −0.39 |

## Findings

1. **On the network types they were trained on, the learned algorithms
   win.** Fugu-lite ranks best in VOD (2.2) and live (1.9), and Pensieve in
   low-latency live (1.3).

2. **On unseen network types, both fall back and RobustMPC leads.** Fugu-lite
   drops to 3.9 (VOD) and 4.2 (live), Pensieve to 5.0 in both. The failures
   are specific, not general. Fugu-lite stays among the best on reordering
   and long RTT, but on bursty loss it stalls 76 s per VOD session against
   32 s for RobustMPC, and on GEO satellite with loss 80 s against 50 s.
   Its predictor never saw loss bursts, so it puts almost no probability on
   very long downloads and doesn't hedge. RobustMPC divides its throughput
   estimate by its recent worst error, which protects it.

3. **Unseen CDN and protocol conditions hurt the hybrid most.** A slow
   origin, a node failure or no connection reuse add long, irregular waits
   for the first byte, and cost Fugu-lite 4–6 times what they cost RobustMPC
   in VOD and live.
   Pensieve copes in VOD and live but not in low-latency live, where an edge
   without chunked transfer costs it −3.2.

4. **The two learned designs fail differently.** Fugu-lite is aggressive: it
   streams the highest bitrate of any algorithm (2,500 kbps in VOD against
   2,320 for RobustMPC) and pays in stalls when its predictions are wrong.
   Pensieve learned to be cautious in VOD (2,060 kbps), which costs quality
   on fast networks but limits the damage on unfamiliar ones.

5. **Both learned to work around chunked delivery.** In low-latency live
   they stream about 2,000–2,240 kbps, close to the chunk-aware dash.js
   hybrid, while the other hand-designed algorithms stay at 300–780 kbps.
   They learned from download times that whole-segment throughput reads low
   under chunked delivery, which no hand-written rule here does except
   dash.js's chunk timing.

6. **This matches the main lesson of the Puffer study** (as recalled): learned
   methods trained in simulation looked best in simulation but did not keep
   their advantage on real, unfamiliar networks. Here the test networks come
   from the same simulator, so the real gap would likely be larger.

## Training seeds

The numbers above come from one training run per algorithm (seed 0). To see
how much they depend on that run, each learned algorithm was retrained with
seeds 0–4 and every model was run on the full test matrix, ranked against
the same nine hand-designed algorithms. Retraining seed 0 reproduced the
published models bit for bit. Full tables:
[results/seed_study.md](results/seed_study.md); predictor accuracy per seed:
[results/fugu_predictor_seeds.md](results/fugu_predictor_seeds.md).

Mean rank among 11 (mean ± standard deviation across the 5 seeds, range in
brackets):

| Algorithm | Mode | Seen network types | Unseen network types |
|---|---|---|---|
| fugu_lite | VOD | 2.4 ± 0.1 (2.2–2.5) | 4.0 ± 0.4 (3.5–4.5) |
| fugu_lite | Live | 1.9 ± 0.1 (1.9–2.1) | 4.3 ± 0.2 (4.1–4.7) |
| fugu_lite | Low-latency live | 5.3 ± 2.2 (3.5–9.1) | 5.4 ± 0.7 (4.6–6.0) |
| pensieve | VOD | 3.6 ± 0.0 (3.5–3.6) | 5.1 ± 0.2 (4.9–5.3) |
| pensieve | Live | 2.8 ± 0.1 (2.7–2.9) | 5.1 ± 0.3 (4.7–5.4) |
| pensieve | Low-latency live | 1.3 ± 0.1 (1.2–1.3) | 3.1 ± 0.2 (2.9–3.2) |
| robust_mpc | VOD | 2.9 ± 0.0 | 2.9 ± 0.0 |
| robust_mpc | Live | 3.3 ± 0.0 | 3.1 ± 0.0 |

1. **Every phase 3 finding holds for all 5 seeds.** These include: Fugu-lite
   beats RobustMPC on seen network types in VOD and live; RobustMPC beats
   both learned algorithms on unseen types; both learned algorithms do
   worse on unseen than on seen types; Pensieve beats RobustMPC in
   low-latency live; a slow origin costs Fugu-lite at least 3 times what it
   costs RobustMPC.

2. **The predictor's edge also holds:** on seen network types every seed
   beats the harmonic-mean rule (median error 8.9–11.5% against 13.2%). On
   unseen types four of five seeds are worse than the rule (10.1–13.0%
   against 10.3%).

3. **Pensieve is stable across seeds; Fugu-lite is not, in two places.**
   - Its mean QoE in VOD ranges from 0.33 to 0.94, and in live from 0.05 to
     1.22, although its ranks barely move. Almost all of that comes from
     one unseen network, `geo_loss_1pct` (a link slower than the lowest
     quality). Seed 1 averages −29 there, the others −9 to −13. *How* a
     learned algorithm fails outside its training data depends on the
     training run.
   - In low-latency live its rank ranges from 3.5 to 9.1 even on seen
     networks (seed 2: mean QoE −0.74 against +0.69 for seed 0). The
     planner's buffer model assumes whole-segment downloads, which fits
     chunked delivery poorly, and small differences in the predictor push
     it one way or the other.

# Per-trace diagnosis: train_0003

One 4G trace, `train_0003`, causes most of the 4G stall time in Part 1: BBA,
BBA-0, BOLA and RobustMPC each stall 45–58 s on it, while the throughput rule
and the dash.js hybrid don't stall at all.

![Bitrate against bandwidth, and buffer with stalls, per algorithm on train_0003](results/diagnose_train_0003.png)

- **Cause:** the link drops below 100 kbps from t = 171 s to 220 s, while
  the 192 s video is still loading.
- **Throughput rule and dash.js hybrid:** they picked slightly below the
  link rate, so their buffer grew to the 60 s cap and they had downloaded the
  whole video by t = 135 s, before the outage.
- **BBA, BBA-0 and BOLA:** buffer-based logic converts spare buffer into
  higher bitrate, so their buffer stayed at 17–20 s. They were still
  downloading when the outage started, and a 49 s outage is longer than that
  buffer.
- **RobustMPC:** it reached 28 s of buffer but had just requested a 4.3 Mbps
  segment, which took 67 s to arrive.

So the 4G stall gap in Part 1 is mostly about how much buffer each algorithm
keeps, tested against one long outage near the end of a short video. A longer
video, or a buffer target that grows with measured variability, would likely
change it. The full text report is in
[results/diagnose_train_0003.md](results/diagnose_train_0003.md); any trace
can be diagnosed with `abrbench.diagnose` (see *Reproduce*).

# Do the results follow published trends?

Phase 2 of the plan asks whether the bench reproduces the direction of
published results. The paper claims below are as I recall them; they still
need checking against the papers.

| Published claim (recalled) | This bench | Match? |
|---|---|---|
| MPC paper (SIGCOMM 2015) and Pensieve (SIGCOMM 2017): RobustMPC beats buffer-based and rate-based baselines on throughput traces | RobustMPC is best or tied in 3 of 4 Part 1 scenarios and has the best mean rank in VOD and live | Yes |
| Same papers: rate-based ranks below buffer-based | Throughput ranks 6.4 vs 3.7 (BBA) in VOD | Yes |
| BBA paper (SIGCOMM 2014): buffer-based cuts rebuffering compared with capacity-based selection at similar bitrate | BBA has *more* stall time than throughput on 4G (2.1 s vs 0.4 s), at higher bitrate (2870 vs 2190 kbps) | **No.** Likely cause: the paper used a much larger buffer and long sessions; here a 60 s cap and a 192 s video favour filling the buffer early (see the diagnosis above) |
| BOLA paper (INFOCOM 2016): BOLA matches or beats throughput-based rules | BOLA ranks 4.1 vs 6.4 for throughput in VOD | Yes |
| Puffer / Fugu (NSDI 2020): in real deployment, simple buffer-based logic was competitive with MPC and learned methods | BBA-0 ranks 2.2 vs 2.1 for RobustMPC in VOD | Consistent (this bench has no real deployment) |
| Pensieve paper: the learned policy beats RobustMPC on the trace sets it was trained for | On seen network types, Pensieve beats RobustMPC in live (2.7 vs 3.3) and low-latency live (1.3 vs 7.4) but not in VOD (3.6 vs 3.0) | Partly |
| Puffer study: learned methods trained in simulation lose their edge on unfamiliar networks | Both learned algorithms fall behind RobustMPC on unseen network types and CDN or protocol conditions | Yes |
| dash.js low-latency work: chunked transfer breaks throughput estimates based on whole segments | Algorithms timing whole segments fall to the lowest quality in low-latency live; the chunk-aware dash.js hybrid does not | Yes |


# Limits

- **Chunk-level only:** loss, reordering, congestion control, handover and
  HTTP/3 are modelled as formulas, not run as real TCP or QUIC. Cubic is
  capped by the Mathis loss formula and BBR is not, so the BBR gain is a
  model assumption; reordering counts as one tenth of the same rate of loss.
  The packet-level layer that would check these (tc/netem or Mahimahi) is not
  built yet.
- **HTTP/2 is not separate:** with one request at a time, it behaves like
  HTTP/1.1 keep-alive here.
- **One video and one ladder per mode,** with synthetic segment sizes.
- **Player rules are partial:** hls.js, Shaka and ExoPlayer are their core
  bitrate rules only (no request abandonment, no LL-HLS partial segments).
  dash.js's low-latency rules (L2A, LoL+) are not implemented; they are off by
  default in dash.js.
- **Scenario and QoE parameters are chosen, not measured:** CDN delays, hit
  rates, satellite RTTs, handover outages and the low-latency penalty weights
  (1.0 per second of latency error, 5.0 per unit of rate change) are set from
  experience and listed for checking in Section 11 of project.md. Standard
  live has no latency term in its QoE.
- **3 seeds per matrix case:** enough for mean ranks across many cases, not
  for strong claims about one case.
- **Learned algorithms:** the published models are one training run each
  (seed 0), with no hyperparameter search. Five seeds show the findings are
  stable, but Fugu-lite's mean QoE on unseen networks and its low-latency
  results vary a lot between runs (see *Training seeds*). Both are
  simplified: Fugu-lite uses one predictor for every
  lookahead step and no TCP statistics; Pensieve uses dense layers and PPO
  instead of convolutions and A3C. The validation score that picked the
  Pensieve checkpoint averages QoE across modes. Training and test networks
  come from the same simulator, so these results say nothing yet about real
  networks.
- **dash.js:** throughput, BOLA, BOLA-O, the 12 s / 6 s switch and
  InsufficientBufferRule are from its source; placeholder buffer, download
  delay, SwitchHistoryRule, request abandonment and initial-bitrate settings
  are not modelled. All rules are assumed to share one priority. The EWMA
  update formula is from an older dash.js version and still needs checking.
- **Scaled real traces:** the 4G logs are scaled ×0.1 to fit the ladder, so they
  show 4G dynamics at lower speeds, not 4G as measured.
- **Three QoE weightings, all from one paper.** The *log* and *hd* constants
  (2.66, 8 and the 1/2/3/12/15/20 HD utilities) are as recalled from the
  Pensieve paper and still need checking.

# Reproduce

```sh
.venv/bin/python -m abrbench.run_mvp                  # Part 1, about 20 s
.venv/bin/python -m abrbench.matrix                   # Parts 2 and 3, about 2.5 min on 8 cores
.venv/bin/python -m abrbench.learned.seed_study       # Training seeds, about 1.5 min
.venv/bin/python -m abrbench.diagnose --ghent train_0003
.venv/bin/python -m abrbench.diagnose --scenario outage_long --seed 0
```

The trained models are in `models/`. Retraining needs PyTorch (see the
README); the training scripts are seeded, but results can differ slightly
across PyTorch versions and machines.

The 4G scenarios need the Ghent logs (`scripts/fetch_belgium_4g.py`); without
them they are skipped.

Results are deterministic apart from the decision-latency columns.

The website (https://aray4702.github.io/adaptabr-bench/) is generated from this file, ALGORITHMS.md and the
README by `python -m abrbench.site`; rebuild it after editing any of them.
