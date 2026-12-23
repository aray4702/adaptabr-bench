# Results

Most results come from the chunk-level simulator (version 0.2.0). Three
checks test it against reality: real TCP and QUIC through emulated networks,
the real dash.js, Shaka and hls.js players in Chrome, and the published
benchmarks of the algorithms' authors. How each algorithm works and how the
learned ones are trained is in [ALGORITHMS.md](ALGORITHMS.md).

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
- **[Learned variants](#learned-variants-tuning-real-data-and-hedging):**
  tuning, real Puffer data, per-step prediction, hedging and Pensieve's
  convolutions.
- **[Validation](#validation-real-tcp-and-quic):** real TCP and QUIC
  (108 sessions), [real BBR](#bbr-on-real-tcp) against Cubic (88 pairs in a
  Linux VM), real players (dash.js, Shaka, hls.js), and the
  [simulator fix](#simulator-fix-020) the TCP check found.
- **[Reproducing published results](#reproducing-published-results):** each
  algorithm against its reference implementation and the state of the art:
  the Pensieve benchmark (11 published schemes), Sabre (the BOLA and DYNAMIC
  authors' simulator), Fugu's predictor on real Puffer data, and the full
  Fugu trained and run on real TCP.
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
| `dashjs-dynamic@3` | Hybrid | dash.js default logic: throughput rule (EWMA × 0.9) until the buffer reaches 12 s, then BOLA with dash.js's startup state and BOLA-O check; back to throughput below 6 s. Capped by InsufficientBufferRule (average throughput × 0.7 × buffer ÷ segment duration, from the 3rd segment on). AbandonRequestsRule cancels a download that is too slow and re-requests the segment at a lower quality |

All run inside the same guard (fall back to BBA on error, invalid output or
over-budget decision); no fallbacks occurred. RobustMPC takes about 3.4 ms per
decision; the others under 0.1 ms.

## Results

Mean QoE per segment (higher is better). **Bold** is the best mean in the
scenario; algorithms whose difference from the best is not significant at 95%
are marked "≈".

| Scenario | throughput | bba-pensieve | bba0 | bola | robust_mpc | dashjs-dynamic |
|---|---|---|---|---|---|---|
| step_drop | 2.150 | 2.459 ≈ | **2.491** | 2.486 ≈ | 2.310 | 1.912 |
| oscillation | 1.638 | 1.348 | 1.739 ≈ | 1.352 | **1.778** | 1.672 |
| markov | 1.268 | 1.538 ≈ | 1.423 | 1.517 | **1.644** | 1.349 |
| belgium_4g | 1.865 | 2.071 | 2.251 | 2.052 | **2.355** | 2.049 |

| Scenario | Metric | throughput | bba-pensieve | bba0 | bola | robust_mpc | dashjs-dynamic |
|---|---|---|---|---|---|---|---|
| oscillation | Switches | 12.0 | 33.0 | 21.8 | 34.1 | 13.8 | **6.9** |
| oscillation | Stall time (s) | 0.09 | 0.14 | 0.40 | **0.00** | 0.20 | 0.38 |
| belgium_4g | Switches | 9.4 | 21.4 | 12.3 | 21.0 | 8.7 | **6.2** |
| belgium_4g | Bitrate (kbps) | 2191 | 2869 | **2914** | 2846 | 2862 | 2321 |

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
   every scenario (6–7 per session, against 8–34 for the others), mainly
   through the BOLA-O check, which blocks up-switches the throughput estimate
   cannot sustain. Its cost is lower bitrate: 380–830 kbps below BOLA,
   depending on the scenario. On real 4G it scores 0.31 below RobustMPC
   (interval −0.52 to −0.01) and 0.18 above the plain throughput rule.

4. **dash.js's safety rules remove its stalls, at a cost in bitrate.**
   InsufficientBufferRule (`@1` → `@2`) cut stall time by 18–48%. Cancelling
   slow downloads (AbandonRequestsRule, `@2` → `@3`) then removed almost all
   of the rest: step_drop 0.93 → 0.03 s, oscillation 1.66 → 0.38 s, markov
   0.84 → 0.18 s (real 4G unchanged at 0.33 s). Most of what `@2` still lost
   was at startup: after one segment the hybrid jumps to level 3–4 with only
   4 s of buffer, because dash.js times throughput from first byte to last
   byte and so does not count the connection setup. `@3` now cancels that
   slow download and re-requests it lower. Each cancellation also costs
   bitrate (95–190 kbps on average) and the bytes already loaded, so QoE
   falls by 0.03–0.11 in every scenario: with stalls already short, the
   rule's insurance costs more than it saves on these traces.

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
   - In all 12 scenario × weighting cases, the default (linear) winner is
     still best or tied for best.
   - Rank correlation with the linear ranking (Kendall τ) is +0.20 to +0.60
     for *log* and +0.60 to +1.00 for *hd*. *Log* favours conservative
     algorithms (BOLA ranks 1st on `step_drop` and `markov`); *hd* rewards
     reaching the top levels.
   - The most weight-sensitive algorithm is BBA-0: on `markov` it ranks 4th,
     6th and 1st under lin, log and hd.
   - So "RobustMPC is best in three of four scenarios" holds only under the
     linear QoE. A weighting-robust statement: RobustMPC is best or tied for
     best in 9 of the 12 cases, and never on `step_drop`.

   Full tables: the "QoE weight sensitivity" section of
   [results/mvp_summary.md](results/mvp_summary.md).

# Part 2: test matrix

Nine hand-designed algorithms on the reduced test plan from Section 3 of
[project.md](project.md): 916 cases × 3 seeds = 2,748 scenario instances,
about 2.5 minutes on 8 cores. Numbers are from simulator 0.2.0, after the loss
fix described under [Simulator fix](#simulator-fix-020).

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
| `hlsjs@2` | hls.js | EWMA of throughput (3 s / 9 s half-lives); highest level whose fetch finishes before the buffer runs out, × 0.95 (× 0.7 to switch up); cancels a download that would run the buffer dry |
| `shaka@2` | Shaka Player | EWMA (2 s / 5 s) of samples taken during downloads; keeps a level while the estimate stays inside its band (÷ 0.95 to × 0.85 of the next); re-decides at most every 8 s and cancels the download in flight when it switches |
| `exoplayer@1` | ExoPlayer | Sliding weighted median of throughput × 0.7; switches up only with 10 s of buffer and never switches down with 25 s or more |

## Findings

1. **The best algorithm depends on the playback mode.**

   | Mode | Best mean rank (of 9) | Next |
   |---|---|---|
   | VOD | RobustMPC 1.9 | BBA-0 2.1 |
   | Live | RobustMPC 1.8 | BBA-0 3.2 |
   | Low-latency live | dash.js hybrid 1.8 | hls.js 2.9 |

   In low-latency live, every algorithm that measures a segment from request
   to last byte sees the idle gaps between chunks as slow throughput, and
   falls to the lowest quality. The dash.js hybrid times only the active
   transfer of each chunk, as dash.js does in low-latency mode, so it is the
   only one that keeps a normal bitrate (mean QoE +0.63 against −0.20 to
   −0.54 for the rest).

2. **In VOD, BBA-0 matches RobustMPC overall but wins different conditions.**
   BBA-0 ranks best on dynamic bandwidth, congestion and handover; RobustMPC
   on outages, loss, reordering and long RTT.

3. **Seeks and joins favour buffer-based logic.** After a seek, channel switch
   or new short video, the buffer-based algorithms and RobustMPC start at a
   low quality: seek latency is about 1 s. The throughput-driven rules
   (throughput, dash.js, hls.js, Shaka, ExoPlayer) reuse the throughput they
   measured before the seek and pick a high first segment: 2.7–4.0 s.

4. **A pause misleads buffer-based logic.** With a 90 s pause, BBA, BBA-0 and
   BOLA stall 4.6–5.6 s per session against under 0.5 s for every
   throughput-driven rule (RobustMPC 1.3 s). The pause adds about 1 s for the
   buffer-based rules (BBA 3.7 s → 4.6 s) and removes most stalls for the
   throughput rule (3.6 s → 0.5 s). Most of the gap comes from one network,
   `geo_loss_1pct`, where the link carries about 0.24 Mbps, below the lowest
   300 kbps quality:
   - Without a pause, every algorithm sits at 300 kbps and stalls 82.6 s.
   - During the pause, the buffer fills because playback stopped, not
     because the network got faster. Buffer-based logic reads the full
     buffer as spare capacity and climbs to 435–464 kbps, which the link
     can't carry. Stalls rise to 107–131 s.
   - The throughput rule and hls.js stay at 300 kbps and spend the extra
     buffer covering the slow link: 9.6 s.

   Buffer level is a good capacity signal only while playback is running.

5. **The industry players rank low in VOD (6.0–7.5 of 9) under the linear
   QoE.** They choose lower bitrates and avoid stalls. That trade costs more
   QoE under weights that favour bitrate, so the ranking depends on the
   weighting as much as on the logic.

6. **Cancelling slow downloads trades bitrate for stalls, and false alarms
   cost more than it saves here.** The dash.js, hls.js and Shaka models now
   cancel a download that is too slow, as the real players do (`@3`, `@2`,
   `@2`). Against the same models without it, in the core part:

   | Player | VOD QoE | VOD stall (s) | VOD bitrate (kbps) | Live QoE |
   |---|---|---|---|---|
   | dash.js hybrid | 0.424 → 0.400 | 2.31 → 2.23 | 2222 → 2090 | 1.113 → 1.071 |
   | hls.js | 0.340 → 0.310 | 2.14 → 2.06 | 1703 → 1558 | 0.866 → 0.818 |
   | Shaka | 0.141 → 0.227 | 2.55 → 2.35 | 2096 → 1967 | 0.979 → 0.907 |

   Cancelling helps after a lasting drop (`step_drop`: +0.13 to +0.42 QoE
   in VOD). It hurts on short interruptions, where the link would have
   recovered before the buffer ran out: the rules see a stalled download,
   cancel it and drop quality anyway (mmWave blockage −0.23 to −0.58,
   LTE→Wi-Fi handover up to −0.52). Shaka's VOD gain comes mostly from one
   network, GEO satellite with 1% loss (+2.7). The mean ranks change by at
   most 0.7. The real-player check below shows the cancelling models are
   closer to the real players.

7. **Origin and edge load matter much more than hit rate.** In VOD, a slow
   origin costs −0.29 QoE and an overloaded edge −0.34, but a low hit rate
   only −0.04, because a miss adds about 100–150 ms to a 4 s segment. In
   low-latency live, an edge without chunked transfer costs −0.60 on average
   and −2.1 for the dash.js hybrid. It holds each request until the whole
   segment exists, which removes the chunk timing the hybrid relies on.

8. **Protocol: connection reuse matters, HTTP/3 barely does here.** No
   keep-alive costs −0.25 in VOD and −0.42 in low-latency live. HTTP/3 gains
   a little in VOD (+0.023, interval +0.012 to +0.034) and at most +0.07 on
   any one network (GEO satellite, LTE→Wi-Fi handover), because a handover
   here costs only one reconnect. BBR gains +0.28 in VOD; in the model this
   comes only from Cubic being capped by the Mathis loss formula. Real BBR in
   a Linux VM gains +0.40 on average on the packet-level sample, matching the
   simulator's +0.38 there, but also helps on satellite links and costs 0.38
   with a deep shared queue, neither of which the model has (see *BBR on
   real TCP*).

9. **Live latency and catch-up.** Standard live runs at about 16–17 s mean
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
| Unseen network types | 11.4% | **10.3%** |

The learned predictor beats the simple rule on familiar networks and falls
behind it on unfamiliar ones (simulator 0.2.0, from
[results/fugu_variants.md](results/fugu_variants.md)).

## Results

Mean rank within each instance, among all 11 algorithms (1 = best), split by
whether the network type was seen in training. The full table is in
[results/matrix_summary.md](results/matrix_summary.md).

| Algorithm | VOD seen | VOD unseen | Live seen | Live unseen | Low-latency seen | Low-latency unseen |
|---|---|---|---|---|---|---|
| robust_mpc | 3.0 | **2.7** | 3.3 | **2.7** | 7.4 | 7.4 |
| bba0 | 3.2 | 3.2 | 4.5 | 5.0 | 8.5 | 8.1 |
| dashjs-dynamic | 7.8 | 7.8 | 6.1 | 5.7 | 2.6 | 2.9 |
| fugu_lite | **2.2** | 3.2 | **1.9** | 3.3 | 4.0 | 3.9 |
| pensieve | 3.6 | 4.6 | 2.7 | 4.3 | **1.4** | **2.7** |

QoE change from CDN conditions and protocols, none of which were in training
(paired against all hits and HTTP/1.1; "hand-designed" is the mean of the
other nine algorithms):

| Mode | Condition | Hand-designed | RobustMPC | Fugu-lite | Pensieve |
|---|---|---|---|---|---|
| VOD | slow origin | −0.29 | −0.33 | **−1.48** | −0.41 |
| VOD | node failure | −0.09 | −0.09 | **−0.52** | −0.08 |
| VOD | no keep-alive | −0.25 | −0.26 | **−1.07** | −0.25 |
| Live | slow origin | −0.19 | −0.29 | **−1.44** | −0.39 |
| Live | node failure | −0.04 | −0.07 | **−0.76** | −0.03 |
| Low-latency | slow origin | −0.21 | −0.08 | **−1.84** | **−1.34** |
| Low-latency | edge without chunked transfer | −0.60 | −0.25 | **−4.73** | **−3.24** |
| Low-latency | no keep-alive | −0.42 | −0.24 | **−1.42** | −0.54 |

## Findings

1. **On the network types they were trained on, the learned algorithms
   win.** Fugu-lite ranks best in VOD (2.2) and live (1.9), and Pensieve in
   low-latency live (1.4).

2. **On unseen network types, both fall back and RobustMPC leads.** Fugu-lite
   drops to 3.2 (VOD) and 3.3 (live), Pensieve to 4.6 and 4.3. The failures
   are specific, not general. In VOD, Fugu-lite still ranks best on
   reordering (1.4) and RTT (1.1) and 2.0 on loss, but 4.2 on handover and
   8.2 on GEO satellite with 1% loss, where it stalls 80 s per session
   against 50 s for RobustMPC and 60 s for Pensieve. Its predictor puts
   almost no probability on the very long downloads of that link and doesn't
   hedge; RobustMPC divides its throughput estimate by its recent worst
   error, which protects it. (Before the simulator fix, bursty loss looked
   like a second failure, with 76 s of stalls; that came from the bug, see
   [Simulator fix](#simulator-fix-020).)

3. **Unseen CDN and protocol conditions hurt the hybrid most.** A slow
   origin, a node failure or no connection reuse add long, irregular waits
   for the first byte, and cost Fugu-lite 4–11 times what they cost RobustMPC
   in VOD and live.
   Pensieve copes in VOD and live but not in low-latency live, where an edge
   without chunked transfer costs it −3.2.

4. **The two learned designs fail differently.** Fugu-lite is aggressive: it
   streams the highest bitrate of any algorithm (2,505 kbps in VOD against
   2,339 for RobustMPC) and pays in stalls when its predictions are wrong.
   Pensieve learned to be cautious in VOD (2,070 kbps), which costs quality
   on fast networks but limits the damage on unfamiliar ones.

5. **Both learned to work around chunked delivery.** In low-latency live
   they stream about 2,030–2,250 kbps, close to the chunk-aware dash.js
   hybrid (2,120), while the other hand-designed algorithms stay at
   300–890 kbps.
   They learned from download times that whole-segment throughput reads low
   under chunked delivery, which no hand-written rule here does except
   dash.js's chunk timing.

6. **This matches the main lesson of the Puffer study** (as recalled): learned
   methods trained in simulation looked best in simulation but did not keep
   their advantage on real, unfamiliar networks. Here the test networks come
   from the same simulator, so the real gap would likely be larger: the
   simulator-trained predictor is off by 125% on real Puffer downloads (see
   [Learned variants](#learned-variants-tuning-real-data-and-hedging)), and
   at packet level Fugu-lite drops from 1.50 to 0.63 QoE (see *Validation*).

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
| fugu_lite | VOD | 2.4 ± 0.1 (2.2–2.5) | 3.4 ± 0.4 (2.9–3.8) |
| fugu_lite | Live | 1.9 ± 0.1 (1.9–2.1) | 3.5 ± 0.2 (3.3–3.9) |
| fugu_lite | Low-latency live | 5.3 ± 2.2 (3.5–9.1) | 5.0 ± 0.9 (3.9–6.1) |
| pensieve | VOD | 3.6 ± 0.0 (3.5–3.6) | 4.6 ± 0.1 (4.6–4.9) |
| pensieve | Live | 2.8 ± 0.1 (2.7–2.9) | 4.4 ± 0.3 (4.0–4.8) |
| pensieve | Low-latency live | 1.3 ± 0.1 (1.2–1.4) | 2.4 ± 0.2 (2.2–2.7) |
| robust_mpc | VOD | 2.9 ± 0.0 | 2.6 ± 0.1 |
| robust_mpc | Live | 3.3 ± 0.0 | 2.6 ± 0.0 |

1. **Every phase 3 finding holds for all 5 seeds.** These include: Fugu-lite
   beats RobustMPC on seen network types in VOD and live; RobustMPC beats
   both learned algorithms on unseen types; both learned algorithms do
   worse on unseen than on seen types; Pensieve beats RobustMPC in
   low-latency live; a slow origin costs Fugu-lite at least 3 times what it
   costs RobustMPC.

2. **The predictor's edge also holds:** on seen network types every seed
   beats the harmonic-mean rule (median error 8.9–11.5% against 13.2%). On
   unseen types four of five seeds are worse than the rule (10.1–13.0%
   against 10.3%). These predictor numbers were measured on simulator 0.1.0;
   the seed-0 rerun on 0.2.0 gives 9.8% and 11.4%.

3. **Pensieve is stable across seeds; Fugu-lite is not, in two places.**
   - Its mean QoE in VOD ranges from 0.67 to 1.30, and in live from 0.50 to
     1.54, although its ranks barely move. Almost all of that comes from
     one unseen network, `geo_loss_1pct` (a link slower than the lowest
     quality). Seed 1 averages −26 (VOD) and −33 (live) there, the others
     −8 to −15. *How* a learned algorithm fails outside its training data
     depends on the training run.
   - In low-latency live its rank ranges from 3.5 to 9.1 even on seen
     networks (seed 2: mean QoE −0.77 against +0.24 for seed 0). The
     planner's buffer model assumes whole-segment downloads, which fits
     chunked delivery poorly, and small differences in the predictor push
     it one way or the other.

# Learned variants: tuning, real data and hedging

The published learned models are one design each. This part tries the
obvious improvements, each as a separate model in `models/variants/`, and
runs every variant against the 9 hand-designed algorithms across the whole
test matrix (rank 1 = best of 10). Full tables:
[results/variant_study.md](results/variant_study.md) and
[results/fugu_variants.md](results/fugu_variants.md).

**Predictor accuracy** (median error of the predicted download time, next
segment; lower is better). *Puffer* is a real day of Puffer downloads
(2025-09-29) that no model trained on.

| Predictor | Seen networks | Unseen networks | Real Puffer |
|---|---|---|---|
| Fugu-lite, published | 9.8% | 11.4% | 124.6% |
| tuned (64 units, lr 0.003) | 9.8% | 10.6% | 393.2% |
| one model per lookahead step | 9.0% | 12.1% | 328.1% |
| trained on Puffer only | 96.1% | 96.6% | 18.9% |
| trained on simulator + Puffer | 9.4% | 12.2% | **18.1%** |
| harmonic mean (no learning) | 13.2% | **10.3%** | 20.2% |

**Streaming** (mean rank of 10, seen → unseen network types):

| Variant | VOD | Live | Low-latency live |
|---|---|---|---|
| Fugu-lite, published | 1.9 → 2.9 | 1.6 → 3.0 | 3.1 → 3.3 |
| Fugu-lite, tuned predictor | 2.2 → 2.5 | 1.7 → 2.1 | 4.6 → 3.7 |
| Fugu-lite, per-step predictors | 2.1 → 3.2 | 1.8 → 3.4 | 2.8 → 4.5 |
| Fugu-lite, Puffer predictor | 8.9 → 8.8 | 9.6 → 8.6 | 9.8 → 8.5 |
| Fugu-lite, mixed predictor | 2.1 → 2.7 | 1.6 → 2.9 | 3.0 → 4.4 |
| **Fugu-lite, hedged** | 2.0 → **2.5** | 1.6 → **2.3** | 2.8 → 3.2 |
| Pensieve, published | 2.8 → 3.9 | 2.0 → 3.7 | 1.3 → 2.3 |
| **Pensieve, tuned** | 2.4 → **2.7** | 1.7 → **2.0** | 1.4 → **1.9** |
| Pensieve, convolutional | 2.9 → 3.8 | 1.9 → 3.3 | 1.3 → 2.2 |

1. **The simulator-trained predictor fails on real downloads.** It is off by
   125% on real Puffer data, against 20% for the harmonic mean. Tuning makes
   it worse there (393%). This is the clearest simulation-vs-reality gap in
   the bench.
2. **Training on both fixes the predictor but not the streaming.** The mixed
   predictor is best on real data (18.1%) and as good as the published one in
   simulation, and streams about the same. The Puffer-only predictor is
   accurate on real data but has never seen the simulator's networks, and
   ranks last.
3. **Better prediction does not mean better streaming.** The per-step and
   tuned predictors predict best in simulation, but on GEO satellite with 1%
   loss their VOD QoE falls to −191 and −50 (published: about −10).
4. **Hedging works.** The hedged Fugu-lite hands the decision to RobustMPC
   whenever its predictor has recently been worse than the harmonic mean
   (35% of decisions). That roughly halves its unseen-network gap and the
   cost of a slow CDN origin (−0.89 against −1.48), and gives the best VOD
   mean QoE of the variants (1.39).
5. **Tuned Pensieve is the best variant.** More exploration during training
   (entropy bonus 0.1 → 0.01, learning rate 0.001) raises its validation
   score from 1.69 to 1.80 and improves every unseen-network rank. Its
   low-latency QoE is the highest in the study (0.95). The convolutional
   version, closer to the paper, is no better.

Pensieve tuning grid (best validation score; published setting 1.691):

| Learning rate | Entropy bonus | Score |
|---|---|---|
| 0.001 | 0.1 → 0.01 | **1.796** |
| 0.0003 | 0.1 → 0.01 | 1.784 |
| 0.0001 | 0.1 → 0.01 | 1.745 |
| 0.001 | 0.03 → 0.003 | 1.672 |
| 0.0001 | 0.03 → 0.003 | 1.639 |
| convolutional, published setting | 0.03 → 0.003 | 1.672 |

# Validation: real TCP and QUIC

The chunk-level simulator models loss, reordering, RTT and protocols with
formulas. The packet-level layer (`abrbench/packet/`) runs the same
algorithms over real HTTPS/1.1 (Linux TCP Cubic) and HTTP/3 (aioquic) in a
Docker container, through netem (delay, loss, reordering) and a token-bucket
bottleneck that follows the bandwidth trace in real time. 108 sessions: 6
algorithms × 18 network/protocol cases, VOD, every request a CDN hit, none
failed. Full table: [results/packet_vs_sim.md](results/packet_vs_sim.md).

![Packet-level vs simulator](results/packet_vs_sim.png)

| What the simulator assumes | Real TCP / QUIC | Verdict |
|---|---|---|
| Clean links (step drop, Markov, outage, 200 ms RTT, competing flow, bufferbloat): a download gets the whole link | 0.97–0.98 of the link | **Holds** |
| 1% loss: Cubic gets 0.52 of the link (Mathis formula) | 0.68 | Too pessimistic |
| 3% loss: 0.30 | 0.35 | Close |
| 5% reordering costs a tenth of 5% loss: 0.75 of the link | 0.39 over TCP, 0.12 over HTTP/3 | **Too optimistic** |
| GEO satellite (600 ms RTT): full link once the connection is open | 0.60; startup 3.9 s against 2.1 s | **Too optimistic** |
| HTTP/3 vs HTTP/1.1: within ±0.1 QoE | −1.10 with reordering, +0.95 on GEO | **Wrong in both directions** |
| No keep-alive on GEO: −2.2 QoE | −3.3 | Too mild |
| BBR is not loss-capped: gain only on random loss (+0.38 on the sample) | +0.40 on average in a Linux VM; also +0.76 on GEO satellite, +1.02 with reordering, −0.38 with a deep shared queue | **Average holds; per network, misses gains and a cost** |

Rank agreement between the two layers is moderate: Kendall tau +0.50 on
average (6 algorithms; 1 = same order). By algorithm, RobustMPC and Pensieve
do best at packet level (both 1.49 QoE). **Fugu-lite does worst** (0.63
against 1.50 in simulation, 13.8 s of stalls against 7.4 s): its predictor
learned the simulator's download times, and real TCP doesn't produce them.

## Simulator fix (0.2.0)

The packet-level check found one bug. In bursty loss the simulator stalled
63 s per session against 0.06 s in reality: a download's loss cap was frozen
at the moment the request was sent, so a request sent during a loss burst
stayed slow after the burst ended. From version 0.2.0 the cap follows the
loss state through the transfer. The whole matrix was rerun; 2,493 of 30,228
results changed, all on networks with loss. Every number in this file is
from 0.2.0. The one finding that changed: Fugu-lite's 76 s of stalls on
bursty loss (Part 3) came from the bug.

## BBR on real TCP

Docker Desktop's Linux kernel has no BBR, so this check runs the same
testbed in an Ubuntu 24.04 VM (Lima, kernel 6.8 with `tcp_bbr`;
configuration in `abrbench/packet/lima-bbr.yaml`). Every session is played
twice, with the video server's TCP on Cubic and on BBR; the client and the
competing flow stay on Cubic. 11 networks × 8 algorithms (the six above plus
the other two buffer-based rules, BBA-0 and BOLA), seed 0: 88 pairs, none
affected by host pauses. The simulator is run on the same cases. Full report:
[results/packet_bbr.md](results/packet_bbr.md).

| Network | Real gain, BBR − Cubic | Simulator gain | Share of the link a download gets, Cubic → BBR |
|---|---|---|---|
| 3% loss | +1.74 | +1.84 | 0.34 → 0.95 |
| 1% loss | +0.93 | +1.29 | 0.66 → 0.96 |
| 5% reordering | **+1.02** | +0.64 | 0.39 → 0.73 |
| GEO satellite | **+0.76** | +0.00 | 0.60 → 0.96 |
| Bursty loss | +0.48 | +0.31 | 0.97 → 0.96 |
| Competing flow | +0.26 | +0.00 | 0.98 → 0.97 |
| Markov, short outage, 200 ms RTT, step drop | −0.13 to −0.04 | +0.00 | about the same |
| Bufferbloat (400 ms queue, competing Cubic flow) | **−0.38** | +0.05 | 0.98 → 0.97 |
| **All 88 pairs** | **+0.40** (+0.27 to +0.54) | +0.38 (+0.25 to +0.51) | |

| Algorithm | Real gain (95% CI) | Simulator gain |
|---|---|---|
| robust_mpc | +0.51 (+0.12 to +0.94) | +0.44 |
| fugu_lite | +0.50 (+0.04 to +1.00) | +0.45 |
| pensieve | +0.49 (+0.13 to +0.94) | +0.36 |
| bba0 | +0.42 (+0.01 to +0.93) | +0.40 |
| dashjs-dynamic | +0.41 (+0.09 to +0.78) | +0.38 |
| bola | +0.36 (+0.06 to +0.71) | +0.29 |
| throughput | +0.28 (+0.02 to +0.58) | +0.34 |
| bba-pensieve | +0.26 (−0.02 to +0.59) | +0.35 |

1. **The simulator's average BBR gain holds:** +0.40 QoE on real TCP against
   +0.38 predicted, with the bitrate up about 400 kbps in both and stall time
   unchanged.
2. **Random loss is where BBR helps, as modelled.** Cubic treats each loss as
   congestion and gets a third to two thirds of the link; BBR keeps about
   95%. The model is close at 3% loss and overstates the gain at 1% (it
   already overstated Cubic's loss at 1%, see the table above).
3. **The model misses gains it has no mechanism for:** on the GEO satellite
   link (+0.76) Cubic is slow to open its window over 600 ms of RTT and BBR
   is not, and with 5% reordering BBR gets 0.73 of the link against 0.39.
   The model credits BBR only for random loss.
4. **The model misses a real cost:** with a deep (400 ms) router queue shared
   with a Cubic bulk flow, BBR loses 0.38 QoE, where the model predicts no
   change. The link share barely moves, so the loss comes from download
   timing rather than throughput; the mechanism is not diagnosed here.
5. **Every algorithm gains,** from +0.26 for the simple buffer-based rule to
   +0.51 for RobustMPC. The three buffer-based rules gain +0.26 to +0.42, in
   the same range as the throughput-based and hybrid ones, so BBR helps
   buffer-based ABR as much as the others. Only bba-pensieve's interval
   reaches zero. With 11 pairs per algorithm, the intervals overlap and the
   ranking between algorithms is not settled.

# Validation: real players

The real dash.js, Shaka Player and hls.js play public test streams in
headless Chrome over the real internet. Chrome's network throttling replays
a bench bandwidth trace every 0.5 s and adds 80 ms per request; the
simulator runs the bench's model of the same player on the same trace with
the stream's real segment sizes.

The models are the current ones, which cancel slow downloads
(`dashjs-dynamic@3`, `shaka@2`, `hlsjs@2`); the stall time of the earlier
models without cancelling is in brackets.

| Player (stream) | Trace | Bitrate kbps real / sim | Stall s real / sim (before) | Same quality (within one step) |
|---|---|---|---|---|
| dash.js 5.3.0 (DASH-IF, 4 s) | Markov | 1378 / 1041 | 0 / 0 (0) | 77% |
| | step drop | 1587–1742 / 1646 | 0 / 0 (**9.4**) | 93% |
| | oscillation | 1846 / 1578 | 0 / 0 (0) | 97% |
| Shaka 5.3.10 (DASH-IF, 4 s) | Markov | 1161 / 894 | 0 / **0.6** (2.6) | 80% |
| | step drop | 1528 / 1512 | 0 / **1.4** (7.1) | 93% |
| | oscillation | 1513 / 1448 | 0 / 0 (0) | 97% |
| hls.js 1.7.5 (Mux, 10 s) | Markov | 2495 / 820 | 0 / 0 (12.0) | 75% (throttle leaked) |
| | step drop | 2149 / 1930 | 0 / 0 (0) | 100% |
| | oscillation | 1055 / 836 | 0 / 0 (0) | 100% (throttle leaked) |

1. **Quality choices mostly match:** 75–100% of segments are within one
   quality step of the model's choice, and average bitrates within about
   25% (dash.js and Shaka) when the throttle held. The models choose a
   little lower than the real players.
2. **Cancelling slow downloads closes most of the stall gap.** The real
   players never stall on these traces. Before the models cancelled slow
   downloads, they stalled 2.6–12.0 s on a sudden drop (and on Markov for
   Shaka and hls.js). With each player's own cancellation rule (dash.js
   AbandonRequestsRule, hls.js emergency abandonment, Shaka's progress
   samples and `shouldAbortCurrentRequest_`), dash.js and hls.js no longer
   stall, and Shaka stalls 0.6 s and 1.4 s. In the full matrix, though,
   cancelling does not raise the players' ranks (Part 2, finding 6):
   their low VOD ranks come from their bitrate choices, not from missing
   cancellation.
3. **The buffer rule matters as much as the bitrate rule.** The first
   comparison gave Shaka and hls.js the simulator's default buffer rule
   (stop when buffer + one segment exceeds the goal). Their sources keep
   fetching while the buffer is below the goal, and hls.js's goal is
   max(60 MB ÷ level bitrate, 30 s), about 220 s at 2 Mbps rather than 30 s.
   Using the real rules cut Shaka's simulated stalls from 12–14 s to
   2.6–7.1 s and removed hls.js's step-drop stall (10.7 s); its choices on
   that trace are then all within one step of the real player's. hls.js also starts from the first variant listed in the
   playlist (2,149 kbps here), not a fixed estimate.
4. **Measurement limit:** Chrome's throttling didn't always hold. Some
   downloads arrived far faster than the trace allows: 57% of bytes in the
   hls.js Markov run, 24% in hls.js oscillation, up to 13% for dash.js,
   none for Shaka. Those runs overstate what the real player could fetch.
   One run per trace for Shaka and hls.js, two for dash.js.

Full tables and charts:
[results/realworld_dashjs.md](results/realworld_dashjs.md),
[results/realworld_shaka.md](results/realworld_shaka.md),
[results/realworld_hlsjs.md](results/realworld_hlsjs.md).

![Shaka Player: real vs simulated quality over time](results/realworld_shaka.png)

# Reproducing published results

Each algorithm is checked against its authors' reference implementation
where one exists, on the benchmark the authors used, next to the best
published result on that benchmark. Third-party code is fetched into
`data/sota/` (not committed; see the README) and was read before running.

## Pensieve benchmark

The standard learned-ABR benchmark: 142 Norway 3G (HSDPA) test traces, the
"Envivio" video (48 × 4 s, 300–4300 kbps) and Pensieve's simulator, from
[Pensieve-PPO](https://github.com/godka/Pensieve-PPO) (BSD-2-Clause, torch
branch, commit a1b2579). It ships per-trace logs for 11 published schemes.
The simulator is ported line by line to `abrbench/sota/pensieve_bench.py`;
replaying the published decisions reproduces every logged download time and
reward exactly (710 sessions). Full table:
[results/sota_pensieve.md](results/sota_pensieve.md).

| Rank | Scheme | Source | QoE |
|---|---|---|---|
| 1–3 | **Pensieve-PPO's recipe, retrained here, 3 seeds (most likely quality)** | ours | **0.988–1.008** |
| 4, 8, 9 | Pensieve-PPO's recipe, retrained here, 3 seeds (sampled, as published) | ours | 0.975–0.986 |
| 5 | Pensieve-PPO pretrained model | published | 0.986 |
| 6 | Comyco (imitation learning, MM 2019) | published | 0.984 |
| 7 | Pensieve-PPO model, run here (sampled) | ours | 0.982 |
| 11 | Our Pensieve, trained on this benchmark | ours | 0.941 |
| 12 | RobustMPC, Pensieve's script ported | ours | 0.933 |
| 13 | Original Pensieve (A3C, SIGCOMM 2017) | published | 0.925 |
| 14 | RobustMPC, Pensieve's implementation | published | 0.925 |
| 16 | robust_mpc | ours | 0.911 |
| 17 | NetLLM (Llama2-7B, SIGCOMM 2024) | published | 0.902 |
| 20 | Genet (SIGCOMM 2022) | published | 0.855 |
| 22 | BOLA, Pensieve-PPO's revised version | published | 0.818 |
| 23 | dashjs-dynamic | ours | 0.797 |
| 25 | fugu_lite (trained on the bench matrix) | ours | 0.784 |
| 27 | rate-based | published | 0.710 |
| 30 | BBA, Pensieve's version | published | 0.639 |
| 31 | bba-pensieve | ours | 0.639 |
| 34 | pensieve (trained on the bench matrix) | ours | 0.572 |

Every scheme's 95% interval over the 142 traces is about ±0.1, so
differences of 0.01–0.02 at the top are within the noise.

1. **The learned state of the art reproduces, from its model and from
   scratch.** Pensieve-PPO's own model, converted to NumPy and run in the
   ported simulator, scores 0.982 against the published 0.986 (it samples
   its actions, so runs differ slightly). Retrained from scratch with
   Pensieve-PPO's recipe (`abrbench/sota/train_pensieve_ppo.py`: 155,400
   epochs, about 1.9 h per seed), three seeds score 0.975, 0.979 and 0.986
   when sampling as published, and 0.988–1.008 when taking the most likely
   quality. The checkpoint was chosen on the *training* traces only.
   Pensieve-PPO chooses its checkpoint by the *test* score; doing the same
   would give 0.989–0.994 (as measured during training, one noise stream for
   all traces). Training details:
   [results/sota_pensieve_ppo_training.md](results/sota_pensieve_ppo_training.md)
   (seed 0).
2. **Our own Pensieve design beats the original when trained on the same
   traces.** Trained with `--bench pensieve` (127 training traces, every
   fifth held out for validation), it scores 0.941 against 0.925 for the
   original A3C model, but below the PPO recipe. The gap is the recipe:
   Pensieve-PPO trains on 2.5 million videos, with
   Monte-Carlo returns and an entropy weight tuned automatically.
3. **Trained on the bench's own networks, it doesn't transfer:** 0.572,
   last but one. The tuned version transfers much better (0.868). The same
   generalisation gap as Part 3, now on someone else's benchmark.
4. **BBA reproduces exactly:** bba-pensieve makes the same choice as
   Pensieve's `bb` on every segment of all 142 traces.
5. **RobustMPC: the paper's version is close, Pensieve's script closer.**
   Our `robust_mpc` scores 0.911 against 0.925 and makes the published
   choice on 88.0% of decisions when both see the same history. A port of
   Pensieve's `mpc.py` scores 0.933, makes 94.8% of the same decisions, and
   plays the identical quality sequence on 15 of 142 traces (ours: 1). Three
   details of the script account for the difference: among equally good
   plans it keeps the last, near the end it plans past the last segment,
   and its record of prediction errors carries over from one test video to
   the next. That last detail is why the rest can't be matched exactly: the
   published run's trace order is unknown. Over the first 5 decisions of
   every trace the port matches 74% with no carried-over errors and 98.7%
   with the errors left by the best-fitting other trace. Details:
   [results/sota_pensieve_mpc.md](results/sota_pensieve_mpc.md).
6. **BOLA cannot be checked here:** Pensieve-PPO's "revised BOLA" uses
   different parameters (3% of decisions agree). Sabre, below, is the
   right reference.
7. **NetLLM** needs a 7-billion-parameter model on a GPU; only its published
   logs are compared.

## Sabre: the BOLA and dash.js DYNAMIC authors' simulator

[Sabre](https://github.com/UMass-LIDS/sabre) (BSD-2-Clause, commit 09b03bb)
is the simulator the BOLA authors used for DYNAMIC, the rule dash.js runs by
default. Setup of its 4G VOD figure (MMSys 2018): the same 40 Belgian 4G
logs as Part 1 (unscaled), a 6-step ladder up to 35 Mbps, 3 s segments and a
25 s buffer. Our algorithms run inside Sabre through an adapter
(`abrbench/sota/sabre_ours.py`), without request abandonment. Full table:
[results/sota_sabre.md](results/sota_sabre.md).

| Scheme | Bitrate (kbps) | Rebuffer ratio | Sabre score |
|---|---|---|---|
| DYNAMIC (Sabre) | 20853 | 0.0019 | **2.863** |
| BOLA (Sabre) | 20723 | 0.0013 | 2.845 |
| THROUGHPUT (Sabre) | 17429 | 0.0017 | 2.700 |
| DYNAMIC (Sabre), no abandonment | 20738 | 0.0023 | 2.852 |
| dashjs-dynamic (ours) | 19282 | 0.0018 | 2.788 |
| bola, Sabre's parameters (ours) | 18658 | 0.0019 | 2.726 |
| bola (ours) | 27048 | 0.0022 | 3.103 |
| robust_mpc (ours) | 27259 | 0.0032 | 3.105 |

1. **dash.js DYNAMIC reproduces within 7%:** 19,282 kbps against Sabre's
   20,738 without abandonment, with fewer stalls. dash.js has changed
   since Sabre's version, so an exact match isn't expected.
2. **BOLA matches the variant it implements.** With its default parameters,
   our BOLA streams 27,048 kbps, against 26,769 for Sabre's BOLA with the
   same settings and no throughput check on up-switches (`-ab -noa`). With
   Sabre's parameters and that check (BOLA-O) it gets 18,658 against
   Sabre's 20,326 (8% lower); the difference is the throughput estimate the check uses.
3. **On this 4G set, the simpler rules beat Sabre's best.** Our BOLA and
   RobustMPC score 3.10 against 2.86 for DYNAMIC: on fast links the
   up-switch check costs more bitrate than it saves in stalls.
4. The learned algorithms, trained on 1–6 Mbps networks, don't transfer to a
   35 Mbps ladder (fugu_lite 1.55, pensieve 2.65).

## Fugu's predictor on real Puffer data

Fugu (Puffer, NSDI 2020) predicts a distribution of download times from TCP
statistics. Its training script (`src/scripts/ttp.py`, StanfordSNR/puffer
commit 24348bb) is ported to `abrbench/sota/fugu_ttp.py` with the same
inputs, 21 bins of 0.5 s, one 64 × 64 model per lookahead step and the same
optimiser. It is trained on 2 days of Puffer data and tested on the next,
with 3% of sessions and 8 epochs instead of Puffer's 14 days and 500 epochs.
Full table: [results/sota_fugu_ttp.md](results/sota_fugu_ttp.md).

| Lookahead step | Bin accuracy, Fugu | Bin accuracy, harmonic mean | Median error, Fugu expected time | Median error, harmonic |
|---|---|---|---|---|
| 1 | **89.6%** | 80.2% | 33.2% | **19.6%** |
| 3 | **88.1%** | 78.1% | 31.0% | **22.3%** |
| 5 | **87.2%** | 77.0% | 34.1% | **24.0%** |

1. **Fugu's design reproduces where Fugu claims it:** TCP statistics put the
   download in the right 0.5 s bin 10 points more often than the harmonic
   mean, at every lookahead step. Fugu-lite's own Puffer predictor, with no
   TCP statistics, gets 84.5% against 77.6% on its test set.
2. **But the bins are coarse for today's downloads.** Two thirds of the
   chunks in the bench's Puffer test set arrive in under 0.25 s (median
   0.18 s), all in the first bin, so the expected time is a poor point
   estimate (33% error against 20%). Fugu's planner uses the
   distribution, not the point estimate, so this costs it less than the
   number suggests.

## Fugu on real TCP (trained in situ)

The full Fugu (`fugu@1`: TCP-statistics predictor + Puffer's stochastic
planner, see ALGORITHMS.md) needs the server's TCP statistics, so it runs
only in the packet-level testbed: real TCP (HTTP/1.1, Cubic) through
emulated networks. As Puffer does, its predictor is trained on sessions from
the same system it plays on: 195 testbed sessions on the 13 training network
types, in two rounds (the second adds sessions played by the round-1 Fugu).
It is then compared, session for session, with RobustMPC, Fugu-lite and BBA
on 11 networks × 2 seeds: 6 network types it was trained on, 5 it never saw.
Full report: [results/fugu_insitu.md](results/fugu_insitu.md).

| Networks | Fugu − RobustMPC, QoE (95% CI) | Stall s, Fugu vs RobustMPC | Bitrate kbps, Fugu vs RobustMPC |
|---|---|---|---|
| Seen in training (12 sessions) | −0.18 (−0.41 to +0.04) | 3.19 vs 0.32 | 2785 vs 2595 |
| Never seen (10 sessions) | **−5.12** (−7.82 to −2.45) | 57.4 vs 0.02 | 2439 vs 1741 |

| Networks | Predictor | Right 0.5 s bin: Fugu / harmonic mean | Mean error (s): Fugu / harmonic mean |
|---|---|---|---|
| Seen | round 2 | **37.0%** / 33.2% | **0.65** / 0.93 |
| Never seen | round 2 | 11.6% / **26.5%** | 1.55 / **0.97** |

1. **The predictor's claim reproduces on the networks it was trained on:**
   TCP statistics put the download in the right bin more often than the
   harmonic mean, and cut the mean error by 30%, as on real Puffer data.
2. **The streaming result does not.** On seen networks Fugu ties RobustMPC
   (the interval includes zero): it picks higher bitrates (+190 kbps) but
   stalls more. Puffer reported Fugu ahead of MPC-HM and RobustMPC-HM; we
   could not show that with 195 training sessions against
   Puffer's months of data.
3. **On networks it never saw, Fugu fails badly:** 1% and 3% loss, bursty
   loss, 5% reordering and a satellite link. Its predictor is worse than the
   harmonic mean there and overestimates speed, so it picks higher bitrates
   than any other algorithm and stalls 57 s per session. The fallback guard
   never stepped in, because Fugu kept answering in time; the bad decisions
   were its own. This is the same pattern as Fugu-lite in simulation (Part
   3), now on real TCP.
4. **Training on its own sessions matters.** The round-1 predictor, trained
   only on the four rule-based algorithms' sessions, stalled in every one of
   the 17 sessions it could be scored on. Adding 39 sessions played by
   round-1 Fugu raised QoE by 1.88 (95% CI +0.13 to +4.84) on the same
   sessions. Its accuracy on other algorithms' downloads barely changed
   (37.0% vs 36.7% on seen networks), so the gain most likely comes from
   the high qualities Fugu chooses itself, which the rule-based sessions
   rarely requested.

The testbed runs in real time. Sessions during which the Mac slept had
pauses of 17 minutes to 1.5 hours; they were discarded and rerun, and the
testbed now does this automatically.

## Reproduction status per algorithm

| Algorithm | Reference | Status |
|---|---|---|
| bba-pensieve | Pensieve's `bb` (Pensieve benchmark) | **Exact:** same decisions on 142/142 traces |
| throughput | Pensieve's rate-based (harmonic mean) | Same family, different estimator: 0.698 vs 0.710 |
| robust_mpc | Pensieve's `mpc` | Close: 0.911 vs 0.925, 88% same decisions. Pensieve's script ported: 0.933, 94.8% same decisions; the rest depends on the unknown trace order |
| bola | Sabre's BOLA | Matches its variant: 27,048 vs 26,769 kbps (BOLA-U); BOLA-O within 8% |
| dashjs-dynamic | Sabre's DYNAMIC; real dash.js 5.3.0 | Within 7% in Sabre; real-player check above |
| bba0 | none public (BBA paper's Netflix code) | Not reproducible |
| hlsjs, shaka | real hls.js and Shaka Player | Real-player check above; with cancellation, stalls 0–1.4 s vs 0 for the real players |
| exoplayer | real ExoPlayer (Android) | Not reproducible here |
| pensieve | Pensieve (A3C), Pensieve-PPO | Our design beats the original (0.941 vs 0.925). State of the art reproduced with its own model (0.982 vs 0.986) and retrained from scratch with its recipe (0.975–0.986 sampled, 3 seeds) |
| fugu_lite | Puffer's TTP | Fugu's predictor reproduced on real Puffer data |
| fugu | Puffer's `puffer.cc`, `puffer_ttp.cc`, `ttp.py` | Re-implemented and run on real TCP, trained in situ: the predictor's advantage reproduces on seen networks (37.0% vs 33.2% right bin); Fugu ties RobustMPC there (−0.18, not significant) and fails on unseen networks (−5.12). Puffer's win over MPC is not reproduced at this data scale |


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
| Same papers: rate-based ranks below buffer-based | Throughput ranks 6.3 vs 3.5 (BBA) in VOD | Yes |
| BBA paper (SIGCOMM 2014): buffer-based cuts rebuffering compared with capacity-based selection at similar bitrate | BBA has *more* stall time than throughput on 4G (2.1 s vs 0.4 s), at higher bitrate (2870 vs 2190 kbps) | **No.** Likely cause: the paper used a much larger buffer and long sessions; here a 60 s cap and a 192 s video favour filling the buffer early (see the diagnosis above) |
| BOLA paper (INFOCOM 2016): BOLA matches or beats throughput-based rules | BOLA ranks 4.0 vs 6.3 for throughput in VOD | Yes |
| Puffer / Fugu (NSDI 2020): in real deployment, simple buffer-based logic was competitive with MPC and learned methods | BBA-0 ranks 2.1 vs 1.9 for RobustMPC in VOD | Consistent (this bench has no real deployment) |
| Pensieve paper: the learned policy beats RobustMPC on the trace sets it was trained for | On seen network types, Pensieve beats RobustMPC in live (2.7 vs 3.3) and low-latency live (1.4 vs 7.4) but not in VOD (3.6 vs 3.0) | Partly |
| Puffer study: learned methods trained in simulation lose their edge on unfamiliar networks | Both learned algorithms fall behind RobustMPC on unseen network types and CDN or protocol conditions; the simulator-trained predictor is off by 125% on real Puffer downloads | Yes |
| Pensieve-PPO / Comyco: on the Pensieve benchmark, PPO and imitation learning beat the original Pensieve | Rerun here: Pensieve-PPO 0.982, and 0.975–0.986 retrained from scratch with its recipe; original Pensieve log 0.925 | Yes (reproduced) |
| Fugu: TCP statistics make download-time prediction more accurate | Fugu's predictor, retrained on real Puffer data: 89.6% vs 80.2% bin accuracy for the harmonic mean | Yes (reproduced) |
| dash.js low-latency work: chunked transfer breaks throughput estimates based on whole segments | Algorithms timing whole segments fall to the lowest quality in low-latency live; the chunk-aware dash.js hybrid does not | Yes |


# Limits

- **Chunk-level models, partly validated:** the matrix models loss,
  reordering, congestion control, handover and HTTP/3 as formulas. The
  packet-level check (108 sessions, one seed) confirms clean links, finds
  the loss cap too pessimistic at 1% loss and reordering and GEO satellite
  too optimistic, and gets HTTP/3 wrong in both directions. Real BBR (in a
  Linux VM; 88 Cubic/BBR pairs, one seed) confirms the simulator's average
  BBR gain but not its per-network pattern. Handover and CDN conditions were
  not run at packet level.
- **Real players, small sample:** one or two runs per trace and three
  traces per player; Chrome's throttling leaked on some runs (see
  *Validation: real players*).
- **HTTP/2 is not separate:** with one request at a time, it behaves like
  HTTP/1.1 keep-alive here.
- **One video and one ladder per mode,** with synthetic segment sizes.
- **Player rules are partial:** hls.js, Shaka and ExoPlayer are their core
  bitrate rules plus, for hls.js and Shaka, cancelling slow downloads; no
  LL-HLS partial segments. Cancelling is not modelled during chunked
  low-latency transfers, and the packet-level player cannot cancel at all
  (it runs dash.js as `@2`). dash.js's low-latency rules (L2A, LoL+) are not
  implemented; they are off by default in dash.js.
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
  simplified: Fugu-lite uses one predictor for every lookahead step and no
  TCP statistics; Pensieve uses dense layers and PPO instead of
  convolutions and A3C (variants with per-step prediction and convolutions
  were tried and are no better here). The validation score that picked the
  Pensieve checkpoint averages QoE across modes. The predictor was tested on
  real Puffer downloads, but the streaming results come from the
  simulator.
- **Reproduction gaps:** bba0 has no public reference implementation;
  ExoPlayer runs only on Android; NetLLM needs a 7B model on a GPU, so only
  its published logs are compared; the Fugu predictor on Puffer data was
  trained on 3% of three days for 8 epochs, not Puffer's 14 days and 500
  epochs; the full Fugu was re-implemented in Python rather than run as
  Puffer's C++, trained on 195 testbed sessions rather than months of
  deployment, and evaluated on 22 sessions, so its confidence intervals are
  wide.
- **dash.js:** throughput, BOLA, BOLA-O, the 12 s / 6 s switch,
  InsufficientBufferRule and AbandonRequestsRule are from its source;
  placeholder buffer, download delay, SwitchHistoryRule and initial-bitrate
  settings are not modelled. All rules are assumed to share one priority. The EWMA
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
.venv/bin/python -m abrbench.learned.variant_study    # Learned variants, a few minutes
.venv/bin/python -m abrbench.packet.run               # Validation: real TCP/QUIC; Docker, about 40 min
.venv/bin/python -m abrbench.realworld                # Validation: real dash.js; Playwright + Chrome
.venv/bin/python -m abrbench.realworld_players        # Validation: real Shaka and hls.js
.venv/bin/python -m abrbench.realworld_players --resimulate   # rerun only the simulator side
.venv/bin/python -m abrbench.sota.pensieve_bench      # Reproduction; needs data/sota (see ALGORITHMS.md section 6)
.venv/bin/python -m abrbench.sota.sabre_bench
.venv/bin/python -m abrbench.sota.fugu_ttp            # needs PyTorch and data/puffer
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
