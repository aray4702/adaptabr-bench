# Results

Most results come from the chunk-level simulator (version 0.3.1, whose
transport model is [fitted to real TCP and QUIC
sessions](#calibrated-transport-model-030) and
[corrected for long lossy paths and handovers](#simulator-031-long-lossy-paths-and-handovers)).
Results not rerun since are marked with their simulator version. Three checks test it against
reality: real TCP and QUIC through emulated networks,
the real dash.js, Shaka and hls.js players in Chrome, and the published
benchmarks of the algorithms' authors. How each algorithm works and how the
learned ones are trained is in [ALGORITHMS.md](ALGORITHMS.md).

- **[Evidence](#evidence-what-real-sessions-confirm):** which findings real
  sessions confirm, which they contradict, and which rest on the simulator
  alone.
- **[Part 1: VOD baseline](#part-1-vod-baseline):** six algorithms, four
  bandwidth scenarios, 30 seeds or 40 real traces each (780 sessions).
- **[Part 2: test matrix](#part-2-test-matrix):** 12 hand-designed
  algorithms across the five dimensions of the plan: playback mode,
  network, CDN, protocol and user behaviour, including a control-theoretic
  rule (PIA), dash.js's low-latency rules (L2A, LoL+) and LL-HLS partial
  segments.
- **[Part 3: learned algorithms](#part-3-learned-algorithms):** a Fugu-style
  hybrid and a Pensieve-style policy, trained on one part of the scenarios and
  tested on the rest, including network types, CDN conditions and protocols
  they never saw (40,320 sessions with all 14 algorithms), plus a
  [check across 5 training seeds](#training-seeds).
- **[Learned variants](#learned-variants-tuning-real-data-and-hedging):**
  tuning, real Puffer data, per-step prediction, hedging and Pensieve's
  convolutions.
- **[Validation](#validation-real-tcp-and-quic):** real TCP and QUIC
  (108 sessions), [real BBR](#bbr-on-real-tcp) against Cubic (88 pairs in a
  Linux VM), real players (dash.js, Shaka, hls.js), the
  [simulator fix](#simulator-fix-020) the TCP check found, and the
  [calibrated transport model](#calibrated-transport-model-030) fitted to
  those sessions.
- **[Reproducing published results](#reproducing-published-results):** each
  algorithm against its reference implementation and the state of the art:
  the Pensieve benchmark (11 published schemes), Sabre (the BOLA and DYNAMIC
  authors' simulator), Fugu's predictor on real Puffer data, and the full
  Fugu trained and run on real TCP.
- **[Per-trace diagnosis](#per-trace-diagnosis-train_0003)** of the trace
  behind most of the 4G stall time.
- **[Do the results follow published trends?](#do-the-results-follow-published-trends)**

# Evidence: what real sessions confirm

The bench uses three tiers of evidence. **The simulator gives breadth**: the
whole matrix, the learned algorithms' training, screening ideas. **A result
counts once real sessions confirm it**: real TCP and QUIC stacks through
emulated links (the testbed), and real players in Chrome for spot checks.
The testbed is itself an emulation, and it has had its own artefacts (see
[the low-latency gap](#the-low-latency-gap-timing-not-the-rules)), so its
setup is checked too. Where a gap between the simulator and the testbed is
explained but can't be closed with one model, the testbed numbers are the
result for those cases (so far: low-latency live with rules that time chunks
from their first byte; [why](#why-the-simulator-misses-first-byte-timing-stalls)).

Each headline finding below carries its tier. The real numbers come from
[results/confirmed.md](results/confirmed.md) (`abrbench.packet.confirmed`,
1,226 real sessions): each algorithm against RobustMPC on identical emulated
conditions, and each CDN or protocol condition against an all-hit CDN over
HTTP/1.1, with 95% confidence intervals.

| Finding | Evidence | Real result |
|---|---|---|
| RobustMPC leads the hand-designed rules in VOD | **Confirmed** | Every other hand-designed rule is worse on real TCP (−0.23 to −0.63 QoE), except BBA-0 (−0.11 ± 0.11, no clear difference) |
| The hls.js, Shaka and ExoPlayer models rank near the bottom in VOD | **Confirmed** | −0.55 to −0.63 against RobustMPC; the simulator has the sign right on 95–100% of instances (the versions without in-download progress events, which the real-time player cannot give) |
| RobustMPC leads plain live | **Partly** | Nothing beats it; the throughput rule (−0.48 ± 0.26) and BOLA (−0.73 ± 0.45) are worse, BBA-0, the dash.js hybrid and PIA are level |
| In low-latency live, the dash.js rules that time chunks lead | **Not confirmed** | It depends on the network. On a testbed without its artefacts (Nagle off, RTT split, chunks timed from their first bytes as dash.js does) they win on steady paths (QoE +2.0 against RobustMPC's +0.1) and stall 18–70 s per session on variable-bandwidth paths and GEO with loss (4.5 s on 1% loss); overall none beats RobustMPC. The simulator misses those stalls because over TLS a player sees a chunk's start only after its first 16 KB record, which inflates chunk throughput ([why](#why-the-simulator-misses-first-byte-timing-stalls)); for these rules the testbed numbers count |
| PIA ranks in the middle | **Partly** | VOD: worse than RobustMPC (−0.25 ± 0.09); live and low-latency live: no clear difference |
| Learned algorithms win on network types they trained on | **Not confirmed** | The published Fugu-lite @4 and Pensieve tie RobustMPC there (+0.03 ± 0.15, +0.03 ± 0.21), as did the older versions and the full Fugu trained in situ |
| …and lose on types they never saw | **Confirmed** | Published Pensieve −0.25 ± 0.12; Fugu-lite @4 −0.10 ± 0.09; the older Fugu-lite −1.47 ± 1.01 |
| Fugu-lite's prediction floor (@2–@4) removes its collapse on unseen networks | **Confirmed** | −0.10 against RobustMPC on unseen network types, against −1.47 without the floor |
| Seeks and joins: buffer-based rules and RobustMPC resume fastest | **Confirmed** | Seeks 1.2–1.3 s (BBA-0, BOLA, RobustMPC) against 2.9–3.6 s (dash.js, throughput rule); swipes 1.0 s against 3.3–3.5 s. The simulator is 0.2–0.4 s optimistic |
| A slow origin costs more than a low hit rate | **Confirmed** | Slow origin −0.53 ± 0.31, overloaded edge −0.21 ± 0.09, low hit rate −0.15 ± 0.13 |
| Losing keep-alive hurts, most on satellite links | **Confirmed** | −1.10 ± 1.07 overall, −3.30 on long-RTT paths |
| BBR on the server helps | **Confirmed** | +0.63 ± 0.18 (simulated +0.57); every algorithm gains |
| HTTP/3 costs 0.23 QoE (aioquic) | **Not confirmed** | No clear difference overall (−0.12 ± 0.24); on long-RTT paths HTTP/3 does better (+1.04) |
| LL-HLS partial segments cost a round trip per part | Simulator only | The testbed has no HTTP/2 or partial segments |
| Cancelling slow downloads | **Partly** | Real players: models that cancel match the real players' stalls; its QoE cost is simulator only (the real-time player cannot cancel for slowness) |
| Per-trace diagnosis of the biggest 4G stall | Simulator only | |
| The simulator's predictions themselves | **Confirmed, with one gap** | On held-out sessions QoE error is 0.24; it has the sign of each difference from RobustMPC right on 83–100% of instances for the hand-designed rules in VOD. Gap: it underestimates the stalls of rules that time chunks from their first bytes (17.8 s real against 3.9 s per session), a measurement effect it can't model for all three rules at once; there the testbed counts |

Still to run on the testbed: user behaviours in live and low-latency
live, the player models and learned algorithms in live modes, CDN and
protocol conditions in live, and LL-HLS partial segments (needs an HTTP/2
server). A host pause that the testbed's guard missed spoiled 7 sessions of
this round; they were found from their downloads, discarded and rerun, and
the guard now ticks every second.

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
| step_drop | 2.061 | 2.395 | 2.387 ≈ | **2.490** | 2.228 | 1.862 |
| oscillation | 1.591 | 1.305 | 1.652 | 1.312 | **1.738** | 1.682 ≈ |
| markov | 1.246 | 1.412 | 1.214 | 1.490 | **1.575** | 1.325 |
| belgium_4g | 1.809 ≈ | 1.912 | 2.076 | 1.944 | **2.197** | 1.909 ≈ |

| Scenario | Metric | throughput | bba-pensieve | bba0 | bola | robust_mpc | dashjs-dynamic |
|---|---|---|---|---|---|---|---|
| oscillation | Switches | 13.0 | 33.9 | 22.8 | 34.0 | 13.7 | **7.0** |
| oscillation | Stall time (s) | **0.00** | 0.07 | 0.41 | **0.00** | 0.08 | 0.22 |
| belgium_4g | Switches | 8.9 | 22.4 | 12.6 | 22.4 | 9.2 | **6.3** |
| belgium_4g | Bitrate (kbps) | 2127 | 2814 | **2850** | 2780 | 2799 | 2195 |

## Findings

1. **No single algorithm wins everywhere.** Under the default (linear) QoE,
   RobustMPC has the best mean in three of four scenarios; on `step_drop` the
   buffer-based BOLA wins, with BBA-0 within the noise, where a fast reaction
   to a large drop matters less than keeping bitrate high. How far this
   holds under other QoE weights is finding 7.

2. **BOLA behaves much like the simple BBA, slightly better.** Its QoE is
   0.01–0.10 above `bba-pensieve` in every scenario (significant on
   `step_drop` and `markov`, within the noise on the other two), with the
   same heavy switching on `oscillation` (34 per session). With a 22 s
   target, BOLA's levels are spread over a buffer range similar to BBA's, so
   on these traces the two make similar choices.

3. **The dash.js hybrid trades bitrate for stability.** It switches the least in
   every scenario (6–7 per session, against 9–34 for the others), mainly
   through the BOLA-O check, which blocks up-switches the throughput estimate
   cannot sustain. Its cost is lower bitrate: 340–820 kbps below BOLA,
   depending on the scenario. On real 4G it scores 0.29 below RobustMPC and
   0.10 above the plain throughput rule, neither significant (intervals
   −0.15 to +0.57 and −0.01 to +0.21).

4. **dash.js's safety rules remove its stalls, at a cost in bitrate.**
   InsufficientBufferRule (`@1` → `@2`) cut stall time by 12–66%. Cancelling
   slow downloads (AbandonRequestsRule, `@2` → `@3`) then removed almost all
   of the rest: step_drop 0.79 → 0.00 s, oscillation 0.93 → 0.22 s, markov
   0.23 → 0.08 s (real 4G 0.47 → 0.42 s). When this rule was added (on
   simulator 0.2.0), most of what `@2` still lost was at startup: after one
   segment the hybrid jumps to level 3–4 with only 4 s of buffer, because
   dash.js times throughput from first byte to last byte and so does not
   count the connection setup; `@3` cancels that slow download and
   re-requests it lower. Each cancellation also costs bitrate (85–175 kbps
   on average) and the bytes already loaded, so QoE falls by 0.07–0.18 in
   every scenario: with stalls already short, the rule's insurance costs
   more than it saves on these traces.

5. **Hysteresis cuts switching but costs stalls with a short buffer.** BBA-0
   switches 25–44% less than `bba-pensieve` but stalls more. An ablation
   (hysteresis alone, rate map alone) shows both of its changes add stalls
   in every scenario with a 5 s reservoir; the paper's design assumed a far
   larger buffer.

6. **Stall time on real 4G is dominated by one trace.** `train_0003` (a long
   outage) causes 53–71% of the 4G stall time of the buffer-based algorithms
   and RobustMPC, which is why those intervals are wide.

7. **The top group mostly holds across QoE weights; the order below it does
   not.** Each session is also scored with the Pensieve paper's other two QoE
   variants: *log* (diminishing returns for higher bitrate, stalls ×2.66) and
   *hd* (HD levels weighted heavily, stalls ×8).
   - In 11 of the 12 scenario × weighting cases, the default (linear)
     winner is still best or tied for best. The exception: on `step_drop`
     under *hd*, BBA-0 beats BOLA.
   - Rank correlation with the linear ranking (Kendall τ) is +0.33 to +0.87
     for *log* and +0.47 to +1.00 for *hd*. *Log* favours conservative
     algorithms (BOLA ranks 1st on `step_drop` and `markov`); *hd* rewards
     reaching the top levels.
   - The most weight-sensitive algorithms are BBA-0 (6th, 6th and 2nd on
     `markov` under lin, log and hd) and the throughput rule (6th, 2nd and
     6th on real 4G).
   - So "RobustMPC is best in three of four scenarios" holds only under the
     linear QoE. A weighting-robust statement: RobustMPC is best or tied for
     best in 9 of the 12 cases, and never on `step_drop`.

   Full tables: the "QoE weight sensitivity" section of
   [results/mvp_summary.md](results/mvp_summary.md).

# Part 2: test matrix

Hand-designed algorithms on the reduced test plan from Section 3 of
[project.md](project.md): 960 cases × 3 seeds = 2,880 scenario instances,
about 7 minutes on 4 cores. Numbers are from simulator 0.3.1, with the
[calibrated transport model](#calibrated-transport-model-030) and its
[0.3.1 corrections](#simulator-031-long-lossy-paths-and-handovers).

The matrix now runs 14 algorithms: the nine of phase 2, three added later
(PIA, dash.js L2A and LoL+; see
[Three more hand-designed rules and LL-HLS parts](#three-more-hand-designed-rules-and-ll-hls-partial-segments)),
and the two learned algorithms of Part 3. All appear in the charts below.
The findings in this section are for the nine phase 2 algorithms: ranks
among those nine, and CDN and protocol averages over them. Adding the other
algorithms did not change any of their results (every run is identical),
but [results/matrix_summary.md](results/matrix_summary.md) ranks and
averages over all of them, so its numbers differ.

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
| Protocol (9) | HTTP/1.1 keep-alive with Cubic (default); no keep-alive; TLS 1.2; BBR; HTTP/3; HTTP/3 with BBR; HTTP/3 with UDP blocked (falls back to TCP); low-latency live only: LL-HLS partial segments over HTTP/1.1 and over HTTP/2 |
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
   | VOD | RobustMPC 1.8 | BBA-0 2.2 |
   | Live | RobustMPC 1.7 | BBA-0 3.1 |
   | Low-latency live | dash.js hybrid 1.9 | hls.js 2.8 |

   In low-latency live, every algorithm that measures a segment from request
   to last byte sees the idle gaps between chunks as slow throughput, and
   falls to the lowest quality. The dash.js hybrid times only the active
   transfer of each chunk, as dash.js does in low-latency mode, so it is the
   only one that keeps a normal bitrate (mean QoE +0.82 against +0.06 to
   −0.23 for the rest).

2. **In VOD, BBA-0 and RobustMPC lead together but win different
   conditions.** BBA-0 ranks best on dynamic bandwidth (2.0 against 2.2) and
   handover (1.8 against 2.1), and ties RobustMPC on congestion (1.7).
   RobustMPC ranks best on outages, loss, reordering, RTT and long RTT
   (1.3–1.7 against BBA-0's 1.8–3.3). Reordering separates them most: the
   calibrated model makes 5% reordering cost Cubic about as much as 2.4%
   loss, and BBA-0 then ranks 3.3.

3. **Seeks and joins favour buffer-based logic.** After a seek, channel switch
   or new short video, the buffer-based algorithms and RobustMPC start at a
   low quality: seek latency is about 0.9 s. The throughput-driven rules
   (throughput, dash.js, hls.js, Shaka, ExoPlayer) reuse the throughput they
   measured before the seek and pick a high first segment: 2.9–3.8 s.

4. **A pause misleads buffer-based logic.** With a 90 s pause, BBA, BBA-0
   and BOLA stall 0.40 s per session on average against 0.16 s for the
   throughput-driven rules and RobustMPC. About half of the gap comes from
   one network, `geo_loss_1pct`, where Cubic carries about 0.8 Mbps (without
   it, 0.26 s against 0.16 s):
   - Without a pause, every algorithm settles near 660 kbps there and stalls
     0–0.8 s per session.
   - During the pause, the buffer fills because playback stopped, not
     because the network got faster. Buffer-based logic reads the full
     buffer as spare capacity and climbs to 1,010–1,060 kbps, which the
     link can't sustain. BBA stalls 3.2 s and BBA-0 6.9 s (BOLA 0.9 s).
   - The throughput-driven rules and RobustMPC also climb (to about
     980 kbps for RobustMPC) but stay within what the link carries, and
     don't stall.

   Buffer level is a good capacity signal only while playback is running.
   (On simulator 0.3.0, which made GEO with loss far too slow, the same
   effect showed as 30–53 s of stalls; the [held-out real-TCP
   sessions](#held-out-check-real-tcp-after-calibration) showed that link
   was too pessimistic.)

5. **The industry players rank low in VOD (6.3–7.7 of 9) under the linear
   QoE.** They choose lower bitrates and avoid stalls. That trade costs more
   QoE under weights that favour bitrate, so the ranking depends on the
   weighting as much as on the logic.

6. **Cancelling slow downloads trades bitrate for stalls, and false alarms
   cost slightly more than it saves here.** The dash.js, hls.js and Shaka
   models cancel a download that is too slow, as the real players do
   (`@3`, `@2`, `@2`). Against the same models without it, in the core part:

   | Player | VOD QoE | VOD stall (s) | VOD bitrate (kbps) | Live QoE |
   |---|---|---|---|---|
   | dash.js hybrid | 0.629 → 0.602 | 0.57 → 0.45 | 2129 → 1981 | 1.266 → 1.224 |
   | hls.js | 0.598 → 0.592 | 0.23 → 0.18 | 1606 → 1483 | 1.030 → 0.971 |
   | Shaka | 0.470 → 0.452 | 0.76 → 0.59 | 1963 → 1869 | 1.156 → 1.103 |

   Cancelling helps after a lasting drop (`step_drop`: +0.16 to +0.24 QoE
   in VOD), and when the network switches to a slower one (Wi-Fi→LTE
   handover, +0.23 to +0.27 for dash.js and hls.js). It hurts on short
   interruptions, where the link would have recovered before the buffer
   ran out: the rules see a stalled download, cancel it and drop quality
   anyway (mmWave blockage −0.10 to −0.48, LTE→Wi-Fi handover up to
   −0.35). On simulator 0.3.0 the mean ranks got worse by 0.1–0.6.
   The real-player check below shows the cancelling models are closer to
   the real players.

7. **Origin and edge load matter much more than hit rate.** In VOD, a slow
   origin costs −0.32 QoE and an overloaded edge −0.37, but a low hit rate
   only −0.06, because a miss adds about 100–150 ms to a 4 s segment. In
   low-latency live, an edge without chunked transfer costs −0.58 on average
   and −2.2 for the dash.js hybrid. It holds each request until the whole
   segment exists, which removes the chunk timing the hybrid relies on.

8. **Protocol: connection reuse and congestion control matter; HTTP/3's
   result depends on the QUIC stack.**
   - No keep-alive costs −0.31 in VOD and −1.16 in low-latency live. Each
     new connection pays its handshakes and restarts slow start, which the
     calibrated model now charges for. Most of the cost is on GEO satellite
     (−2.9 in VOD, −11.8 in low-latency live), where every round trip takes
     600 ms; on loss and reordering it gains a little (+0.1 to +0.4 in VOD),
     because a fresh connection starts without the loss-limited window.
   - BBR gains +0.30 in VOD: on loss (+0.56 at 1%, +1.21 at 3%), reordering
     (+0.86) and GEO satellite (+0.65, where Cubic's window stops growing),
     and nothing on clean links.
   - HTTP/3 costs −0.23 in VOD (interval −0.30 to −0.17). Almost all of it
     is 5% reordering (−2.02) and loss (−0.31, −0.44); it gains on GEO
     satellite (+0.58) and is within ±0.1 elsewhere. The HTTP/3 model is
     fitted to aioquic, the only QUIC stack the testbed measured, which
     handles reordering badly and sends 1,200-byte packets. Production QUIC
     stacks may well do better, so treat this as aioquic's result, not
     HTTP/3's. (0.2.0 gave HTTP/3 +0.02.)

9. **Live latency and catch-up.** Standard live runs at about 15–17 s mean
   latency (target 12 s; no catch-up). In low-latency live, the catch-up
   controller keeps latency within 0.28–0.48 s of the 3 s target, and a
   5 s pause causes 1.7–2.0 jumps to the live edge per session.

## Three more hand-designed rules and LL-HLS partial segments

Three rules from the families the bench lacked, reimplemented from their
paper or source (details in [ALGORITHMS.md](ALGORITHMS.md)):

| Label | Source | Core of the rule |
|---|---|---|
| `pia@1` | PIA (Qin et al., INFOCOM 2017) | Control theory: a PI controller on the buffer level (target 60 s in VOD), with the paper's gains and anti-windup, plus a 5-step least-squares look-ahead that damps switching |
| `dashjs-l2a@1` | dash.js 5.3.0 L2A-LL | Online learning: a weight vector over the bitrates, updated by projected gradient descent toward a 1.5 s buffer target |
| `dashjs-lolp@1` | dash.js 5.3.0 LoL+ | A self-organising map over (throughput, latency, rebuffer, switch) with weights picked by a dynamic weight selector; also sets the playback rate |

Mean rank among the 12 hand-designed algorithms (1 = best):

| Algorithm | VOD | Live | Low-latency live |
|---|---|---|---|
| robust_mpc | **1.9** | **2.4** | 7.8 |
| bba0 | 2.4 | 4.3 | 9.2 |
| dashjs-dynamic | 8.0 | 6.3 | 3.0 |
| pia | 7.2 | 5.9 | 5.7 |
| dashjs-l2a | 7.8 | 5.5 | **2.7** |
| dashjs-lolp | 6.6 | 6.8 | 3.4 |

| Algorithm | Mode | Mean QoE | Bitrate (kbps) | Stall per session (s) | Switches |
|---|---|---|---|---|---|
| pia | VOD | 0.58 | 2,381 | 1.86 | 5.0 |
| robust_mpc | VOD | 1.61 | 2,269 | 0.55 | 12.3 |
| dashjs-l2a | Low-latency live | **0.92** | 2,274 | 4.98 | 14.9 |
| dashjs-lolp | Low-latency live | 0.76 | 1,874 | 2.13 | 38.1 |
| dashjs-dynamic | Low-latency live | 0.82 | 1,999 | 4.37 | 8.5 |
| pia | Low-latency live | 0.12 | 1,637 | 8.59 | 2.3 |

1. **The low-latency rules do what they were built for.** L2A ranks best
   of the hand-designed algorithms in low-latency live (2.7, mean QoE
   0.92) and LoL+ third (3.4), next to the chunk-aware dash.js hybrid.
   Both time chunks as dash.js does, so they keep a normal bitrate where
   rules that time whole segments fall to the lowest quality.
2. **They trade differently.** L2A pushes bitrate (2,274 kbps) and stalls
   more (5.0 s per session). LoL+ is the most cautious of the three: 2.1 s
   of stalls and the lowest latency error (0.45 s from the 3 s target),
   but it switches quality 38 times per session (on real TCP the same code
   switches 9 times where the simulator says 40: see
   [PIA, L2A and LoL+ on real TCP](#pia-l2a-and-lol-on-real-tcp)). On GEO satellite with 1%
   loss both rank last of the 12 in low-latency live (L2A 11.6, LoL+ 11.4;
   7.0 s and 3.8 s of stalls), where most rules sit at the lowest quality
   and stall 0.5 s. (On simulator 0.3.0, which made that link far slower,
   LoL+ was the only rule that coped there.)
3. **They depend on the CDN more than any other rule.** A slow origin
   costs L2A −2.14 in low-latency live and LoL+ −0.57 (RobustMPC −0.08); an
   edge without chunked transfer costs them −2.43 and −2.25.
4. **PIA, a buffer controller tuned for VOD, ranks in the middle.** It
   holds a high bitrate (2,371 kbps in VOD, more than RobustMPC) and
   switches least (5 per session), but stalls three times as long as
   RobustMPC (1.9 s against 0.55 s). Its PI loop reacts to the buffer, not to the
   network, so it is late on sudden drops and lossy links (VOD QoE on 3%
   loss −1.22, RobustMPC +0.48). In low-latency live there is almost no
   buffer to control, and it stalls 8.6 s per session.

**LL-HLS partial segments.** The low-latency mode delivers each 2 s segment
as 4 chunks over one request (chunked transfer). LL-HLS instead publishes
each 0.5 s part as its own file, and the player asks for each part, held
by the server until the part exists. Over HTTP/1.1 the player sends the
next request when the previous part ends, so each part costs a round trip;
over HTTP/2 it can send it as soon as the previous part starts arriving.
hls.js times each part's active transfer, as it does with parts. Paired
against chunked transfer, mean over the 12 hand-designed algorithms on the
11 protocol-sensitive networks:

| Delivery | QoE change | Stall per session (s) | Live-edge jumps | Mean latency (s) |
|---|---|---|---|---|
| Chunked transfer (default) | – | 2.07 | 0.19 | 3.40 |
| Parts over HTTP/1.1 | −0.92 (−1.09 to −0.76) | 10.21 | 2.10 | 3.69 |
| Parts over HTTP/2 | −0.46 (−0.58 to −0.35) | 6.77 | 1.44 | 3.60 |

Join delay is the same in all three (0.45 s).

5. **Parts cost a round trip per part.** On GEO satellite (600 ms round
   trip) every part takes longer to request than to play, so the player
   falls behind and jumps to the live edge: −7.6 QoE over HTTP/1.1, −5.7
   over HTTP/2. Over HTTP/1.1 the long-haul (−1.5) and reordering (−0.9)
   links lose too.
6. **HTTP/2 removes almost all of that cost except on GEO.** Pipelining
   the part requests makes parts match chunked transfer within ±0.15 QoE
   on every other network. hls.js, built for parts, is the only rule that
   gains from them over HTTP/2 (+0.07).

# Part 3: learned algorithms

Two learned algorithms, trained in the simulator on a training split and
tested on the same matrix as Part 2.

| Label | Kind | What it is |
|---|---|---|
| `fugu_lite@4` | Hybrid (learned + rule) | In the style of Fugu (Puffer project). A neural network predicts, for a segment of a given size, a probability distribution over its download time (21 bins) from the last 8 downloads, floored at 0.9 of the time the recent throughput implies, measured without chunked delivery's idle gaps (see [Fugu-lite versions 2 to 4](#fugu-lite-versions-2-to-4-a-floor-on-predictions)). A 5-segment MPC then maximises *expected* QoE under that distribution |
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

Training cost on 8 cores: Fugu-lite about 1 minute (226,000 simulated
downloads from 3,744 sessions played by four different ABR rules), Pensieve
about 3 minutes (3,000 PPO iterations × 64 sessions). The best checkpoint was
picked on the validation split. The published models are trained on the
calibrated simulator (0.3.0). They are tested on 0.3.1, which differs only
on lossy long paths and handovers, none of which is in the training network
types, so retraining on 0.3.1 would give the same models. The earlier models,
trained on 0.1.0, are compared in
[Retraining on the calibrated simulator](#retraining-on-the-calibrated-simulator). Details:
[results/fugu_predictor.md](results/fugu_predictor.md) and
[results/pensieve_training.md](results/pensieve_training.md).

## Is the learned predictor better?

Median error predicting download time, on held-out sessions:

| | Learned (Fugu-lite) | Harmonic mean of the last 5 (RobustMPC's input) |
|---|---|---|
| Seen network types | **9.5%** | 13.5% |
| Unseen network types | 11.8% | **10.1%** |

The learned predictor beats the simple rule on familiar networks and falls
behind it on unfamiliar ones ([results/fugu_predictor.md](results/fugu_predictor.md)).
The median hides how far off it can be there: its cross-entropy on unseen
types is 2.39, against 1.00 on seen ones (the model trained on 0.1.0, on
0.1.0's data: 1.55).

## Results

Mean rank within each instance, among all 14 algorithms (1 = best), split by
whether the network type was seen in training. The full table is in
[results/matrix_summary.md](results/matrix_summary.md).

| Algorithm | VOD seen | VOD unseen | Live seen | Live unseen | Low-latency seen | Low-latency unseen |
|---|---|---|---|---|---|---|
| robust_mpc | 3.0 | **2.5** | 3.9 | **3.1** | 9.8 | 9.4 |
| bba0 | 3.2 | 3.8 | 5.5 | 5.9 | 11.4 | 10.7 |
| dashjs-dynamic | 9.4 | 10.3 | 7.7 | 8.1 | 3.5 | 4.3 |
| dashjs-l2a | 9.5 | 9.6 | 7.0 | 7.1 | **2.4** | 4.5 |
| dashjs-lolp | 8.9 | 7.9 | 8.6 | 8.4 | 4.1 | 5.1 |
| fugu_lite (@4) | **2.5** | 3.4 | **2.6** | 4.1 | 5.1 | 5.6 |
| pensieve | 3.9 | 5.5 | 3.0 | 5.8 | 2.6 | **3.8** |

QoE change from CDN conditions and protocols, none of which were in training
(paired against all hits and HTTP/1.1; "hand-designed" is the mean of the
12 hand-designed algorithms):

| Mode | Condition | Hand-designed | RobustMPC | Fugu-lite (@4) | Fugu-lite (@3) | Pensieve |
|---|---|---|---|---|---|---|
| VOD | slow origin | −0.39 | −0.37 | **−0.82** | −3.80 | −0.42 |
| VOD | node failure | −0.09 | −0.09 | **−0.25** | −0.98 | −0.10 |
| VOD | no keep-alive | −0.31 | −0.39 | −0.47 | −1.29 | −0.39 |
| Live | slow origin | −0.29 | −0.30 | **−0.87** | −4.17 | −0.38 |
| Live | node failure | −0.05 | −0.06 | **−0.24** | −2.02 | −0.01 |
| Low-latency | slow origin | −0.45 | −0.08 | −0.19 | −3.57 | **−1.06** |
| Low-latency | edge without chunked transfer | −0.96 | −0.22 | −1.12 | −5.12 | **−3.20** |
| Low-latency | no keep-alive | −1.18 | −1.16 | −1.11 | −2.31 | −1.50 |

## Findings

1. **On the network types they were trained on, the learned algorithms
   win in VOD and live.** Fugu-lite ranks best in VOD (2.5) and live (2.6).
   In low-latency live, dash.js's L2A rule (2.4) now edges out Pensieve
   (2.6); Pensieve was best there before the low-latency rules were added.

2. **On unseen network types, both fall back and RobustMPC leads in VOD
   and live.** Fugu-lite drops to 3.4 (VOD) and 4.1 (live), Pensieve to 5.5
   and 5.8. In low-latency live Pensieve still leads (3.8). The failures
   are specific, not general:
   - Without a floor (version 1, simulator 0.3.0), Fugu-lite stalled 545 s
     per VOD session on GEO with 1% loss and 93 s on plain GEO. With version
     4's floor it stalls 0.7 s and 0.3 s on simulator 0.3.1 (RobustMPC 0 s
     and 0 s, Pensieve 2.7 s and 0 s). On 0.3.1 GEO + loss carries about
     0.8 Mbps, so it is a much milder test than it was on 0.3.0.
   - **Caveat:** version 4's floor fraction was chosen on validation
     instances that include the unseen network types (other seeds). Its
     unseen-network results are therefore not a clean test of
     generalisation. Version 3, whose floor was fixed in advance, is the
     clean test: on plain GEO it still stalls 58 s, and in the variant
     study it ranks 5.2 on unseen VOD networks against version 4's 3.1
     (of 13).
   - RobustMPC divides its throughput estimate by its recent worst error,
     which protects it.
   - (Before the simulator fix, bursty loss looked like a second failure,
     with 76 s of stalls; that came from the bug, see
     [Simulator fix](#simulator-fix-020).)

3. **Unseen CDN and protocol conditions hurt the hybrid most.** A slow
   origin, a node failure or no connection reuse add long, irregular waits
   for the first byte, which were not in the predictor's training data.
   They cost Fugu-lite 1.2–4 times what they cost RobustMPC in VOD and
   live with version 4's floor, and 3–35 times with version 3's. Pensieve
   copes in VOD and live but not in low-latency live, where an edge without
   chunked transfer costs it −3.2.

4. **The two learned designs fail differently.** Fugu-lite is aggressive: it
   streams the highest bitrate of any algorithm (2,402 kbps in VOD against
   2,269 for RobustMPC; 2,466 without the tighter floor, on 0.3.0) and pays
   in stalls when its predictions are wrong. Pensieve learned to be cautious
   in VOD (1,992 kbps), which costs quality on fast networks but limits the damage
   on unfamiliar ones.

5. **Pensieve learned to work around chunked delivery.** In low-latency live
   it streams about 2,160 kbps, close to the rules built for it (dash.js
   hybrid 2,000, L2A 2,270, LoL+ 1,870), while the other hand-designed
   algorithms stay at 300–1,640 kbps. It learned from download times that
   whole-segment throughput reads low under chunked delivery. Fugu-lite's
   predictor learned it too (2,190 kbps without the floor, 2,020 with
   version 3's floor, 1,710 with version 4's tighter one); version 2's
   floor, computed from the low whole-segment throughput, pulled it down to
   1,410 kbps.

6. **This matches the main lesson of the Puffer study** (as recalled): learned
   methods trained in simulation looked best in simulation but did not keep
   their advantage on real, unfamiliar networks. Here the test networks come
   from the same simulator, so the real gap would likely be larger: the
   simulator-trained predictor is off by 160% on real Puffer downloads (see
   [Learned variants](#learned-variants-tuning-real-data-and-hedging)). At
   packet level the old simulator (0.2.0) put Fugu-lite at 1.50 QoE against
   0.63 on real TCP; the calibrated one puts it at 0.28 (see *Validation*;
   those sessions were played by the model trained on 0.1.0).

## Retraining on the calibrated simulator

The learned models were first trained on simulator 0.1.0 and tested on later
versions. They were retrained on 0.3.0 (calibrated to real TCP and QUIC)
with the same settings and seeds, so training and test now use the same
simulator. The earlier models are kept in `models/sim010/`, because the
real-TCP sessions and the Pensieve and Sabre benchmarks were played with
them.

Mean QoE in VOD, Fugu-lite as version 1 (without the floor added
afterwards; all 5 seeds behave the same way):

| Model | Seen network types | Unseen, without the two GEO links | GEO + 1% loss | GEO satellite |
|---|---|---|---|---|
| Fugu-lite trained on 0.1.0 | 1.80 | 1.70 | −5.6 | 0.2 |
| Fugu-lite trained on 0.3.0 | 1.78 | 1.65 | **−71.6** | **−9.6** |
| Pensieve trained on 0.1.0 | 1.58 | 1.46 | −4.7 | 0.8 |
| Pensieve trained on 0.3.0 | 1.56 | 1.45 | −7.4 | 0.8 |

1. **On seen networks, training on the calibrated simulator changes almost
   nothing** (QoE within 0.1 in every mode). The hand-designed algorithms'
   results are unchanged.
2. **It does not make the learned algorithms generalise better.** Fugu-lite
   gets much worse on the two GEO links and under slow CDN origins, Pensieve
   slightly worse on GEO with loss. On the other unseen networks VOD QoE
   moves by at most 0.16.
3. **The GEO collapse is how the predictor extrapolates, not a training
   accident.** All five Fugu-lite seeds do it (−42 to −181 on GEO + 1%
   loss), and so did the tuned and per-step predictors trained on 0.2.0
   (−32 and −142). The 0.1.0 model was the exception. The calibrated
   simulator gives that link 0.31 Mbps, just above the lowest quality, a
   value extrapolated from measurements on other links.
## Fugu-lite versions 2 to 4: a floor on predictions

`fugu_lite@2` floors each predicted download time at half the time the
recent throughput implies (segment size ÷ harmonic mean of the last 5
downloads). Probability the network puts on faster times moves to the
floor. `fugu_lite@3` measures that throughput without chunked delivery's
idle gaps (size ÷ (time to first byte + time bytes were flowing)). The 0.5
in both was set in advance and not tuned, so their unseen-network results
stay a fair test. `fugu_lite@4`, the published version, raises the floor
to 0.9 of that time. Same model in all four; only the planner's input
changes.

**Choosing 0.9.** Fractions 0.5 to 1.0 were run on 1,832 validation
instances: every test-matrix case with two validation seeds, never the test
seeds 0–2. The rule was fixed in advance: the highest mean QoE averaged
over the three modes; within 0.01 of the best, the smallest fraction. 0.9
and 1.0 tie (+1.053); RobustMPC scores +0.827 and no floor −1.360. Rerun on
simulator 0.3.1 with 1,920 instances (the matrix has since gained the LL-HLS
part cases), the rule still picks 0.9: +1.073 against +1.079 for 1.0,
RobustMPC +0.862, no floor −0.410. Full table:
[results/fugu_floor_validation.md](results/fugu_floor_validation.md).
The validation instances include the network types Fugu-lite never trained
on, so version 4's unseen-network results are tuned on those types (with
other seeds) and are not a clean test of generalisation; version 3's are.

The versions were compared on simulator 0.3.0 (the table and findings
below). Only version 4 was rerun on 0.3.1; see the note after the findings.

| Mean QoE (simulator 0.3.0) | VOD, v1 → v2 → v4 | Live, v1 → v2 → v4 | Low-latency live, v1 → v2 → v3 → v4 |
|---|---|---|---|
| All networks | −1.80 → 1.22 → **1.45** | −5.28 → 1.24 → **1.60** | −2.92 → −0.26 → 0.13 → **0.30** |
| Seen network types | 1.78 → 1.77 → 1.78 | 1.84 → 1.86 → 1.84 | 0.54 → 0.13 → 0.60 → **0.61** |
| Unseen, without the two GEO links | 1.65 → 1.66 → **1.70** | 1.79 → 1.78 → **1.81** | 0.92 → 0.56 → **0.92** → 0.84 |
| GEO + 1% loss | −71.6 → −4.6 → **−4.4** | −155.7 → −3.0 → **−2.8** | −75.5 → −7.3 → −7.3 → −7.3 |
| GEO satellite | −9.6 → −4.2 → **0.9** | −11.1 → −7.5 → **1.1** | −9.8 → −5.6 → −5.7 → **−1.0** |

In VOD and live, version 3 gives the same results as version 2: there is
no chunked delivery, and the two throughputs differ only when a handover
interrupts a download, which moves Fugu-lite's QoE on LTE → Wi-Fi by 0.015.
RobustMPC, for comparison: VOD 1.45 on all networks, 0.88 on GEO; live 1.55.

1. **The 0.5 floor removes the catastrophe and changes nothing else in VOD
   and live.** On GEO with 1% loss version 2 matches RobustMPC (VOD −4.6
   against −4.3). Every seed gets −4.6 there (version 1: −42 to −181).
2. **The 0.9 floor also fixes the plain GEO link:** VOD stalls fall from
   58 s per session to 0.3 s (RobustMPC 0 s), and bitrate there from 2,892
   to 1,932 kbps. Version 4 ties RobustMPC on mean VOD QoE (1.45) and leads
   it in live (1.60 against 1.55).
3. **It shrinks the unseen CDN and protocol costs most:** a slow origin
   costs −0.82 in VOD instead of −3.80 (RobustMPC −0.37), no keep-alive
   −0.47 instead of −1.28, an edge without chunked transfer in low-latency
   live −1.12 instead of −5.12.
4. **Its cost is bitrate:** 2,384 kbps in VOD instead of 2,466, and 1,859
   instead of 2,193 on seen low-latency networks. Stalls fall (VOD seen
   networks 1.9 → 1.4 s per session; RobustMPC 0.8 s). In low-latency live
   on unseen networks without the GEO links it is a little worse than
   version 3 (0.84 against 0.92).
5. **Version 2's 0.5 floor cost Fugu-lite in low-latency live; version 3
   removed that cost.** Under chunked delivery whole-segment throughput
   reads low, so version 2's floor was too cautious (bitrate on seen
   networks 2,258 → 1,416 kbps). Measured without the idle gaps, version 3
   is back at 2,193 kbps.
6. **Overall,** among all 14 algorithms version 4 ranks 2.9 in VOD (tied
   with RobustMPC), 3.0 in live (best) and 5.4 in low-latency live, behind
   Pensieve (3.1), L2A (3.2), dash.js (3.9) and LoL+ (4.0).

**On simulator 0.3.1,** where Cubic carries about 0.8 Mbps on GEO + 1% loss
instead of 0.3, that link stops being a disaster for every algorithm:
version 4 scores −0.57 there in VOD (RobustMPC −0.44), −0.41 in live
(−0.11) and −0.60 in low-latency live (−0.60). Everything else is the same
within 0.03. Mean QoE over all networks is 1.61 in VOD (RobustMPC 1.61),
1.69 in live (1.66) and 0.58 in low-latency live. Among the 14, version 4
ranks 2.9 in VOD (RobustMPC 2.8), 3.3 in live (best) and 5.4 in
low-latency live.

## Training seeds

The numbers above come from one training run per algorithm (seed 0). To see
how much they depend on that run, each learned algorithm was retrained with
seeds 0–4 on simulator 0.3.0, and every model was run on the full test
matrix (now on 0.3.1), ranked against the same 12 hand-designed algorithms. Seed 0 is the
published model. Full tables: [results/seed_study.md](results/seed_study.md);
predictor accuracy per seed:
[results/fugu_predictor_seeds.md](results/fugu_predictor_seeds.md).

Mean rank among 14 (mean ± standard deviation across the 5 seeds, range in
brackets):

| Algorithm | Mode | Seen network types | Unseen network types |
|---|---|---|---|
| fugu_lite (@4) | VOD | 2.3 ± 0.1 (2.2–2.5) | 3.2 ± 0.1 (3.0–3.4) |
| fugu_lite (@4) | Live | 2.4 ± 0.2 (2.2–2.6) | 4.2 ± 0.3 (3.9–4.6) |
| fugu_lite (@4) | Low-latency live | 5.4 ± 0.6 (4.8–6.1) | 6.0 ± 0.8 (5.4–7.3) |
| pensieve | VOD | 3.9 ± 0.1 (3.8–4.2) | 5.6 ± 0.3 (5.3–5.9) |
| pensieve | Live | 3.0 ± 0.1 (2.8–3.1) | 5.6 ± 0.5 (4.9–6.2) |
| pensieve | Low-latency live | 2.3 ± 0.3 (1.8–2.6) | 3.8 ± 0.2 (3.5–3.9) |
| robust_mpc | VOD | 3.0 ± 0.1 | 2.5 ± 0.0 |
| robust_mpc | Live | 3.9 ± 0.0 | 3.1 ± 0.0 |

1. **Seven of the eight phase 3 findings hold for all 5 seeds.** Fugu-lite
   beats RobustMPC on seen network types in VOD and live; RobustMPC beats
   both learned algorithms on unseen types in VOD and live; both learned
   algorithms do worse on unseen than on seen types; Pensieve beats
   RobustMPC in low-latency live. One changed with version 4's tighter
   floor: a slow origin no longer costs Fugu-lite 3 times what it costs
   RobustMPC in VOD for any seed (−0.80 to −0.91 against −0.37, about 2.3
   times; with version 3 it held for every seed).
   - On simulator 0.3.0, seed 1 of Fugu-lite edged past RobustMPC on unseen
     live networks (3.3 against 3.4). On 0.3.1, where GEO + loss no longer
     floors every algorithm to the same low QoE, RobustMPC is ahead for
     every seed (3.1 against 3.9–4.6).

2. **The predictor's edge also holds:** on seen network types every seed
   beats the harmonic-mean rule (median error 9.5–10.8% against 13.5%). On
   unseen types every seed is worse than the rule (11.8–13.9% against
   10.1%; the 0.1.0 models: four of five, 10.1–13.0% against 10.3%).

3. **Both are now stable across seeds in VOD and live.**
   - Pensieve's mean QoE is 1.38–1.42 in VOD and 1.61–1.66 in live;
     Fugu-lite's (version 4) 1.61–1.63 and 1.65–1.74 (on 0.3.0: Pensieve
     1.11–1.25 and 1.43–1.54, Fugu-lite 1.45–1.48 and 1.56–1.65; version 3
     1.19–1.31 and 1.24–1.48).
   - On 0.3.0, without the floor, Fugu-lite's spanned −6.5 to −0.3 in VOD
     and −5.7 to −1.6 in live, almost all of it the GEO + 1% loss link
     (−42 to −181 by seed). *How badly* a learned algorithm fails outside
     its training data depended on the training run; the floor (version 2
     on) turned that into the same −4.6 for every seed.
   - In low-latency live Fugu-lite's rank ranges from 4.8 to 6.1 (of 14)
     even on seen networks. The planner's buffer model assumes whole-segment
     downloads, which fits chunked delivery poorly, and small differences
     in the predictor push it one way or the other.

# Learned variants: tuning, real data and hedging

The published learned models are one design each. This part tries the
obvious improvements, each as a separate model in `models/variants/`, and
runs every variant against the 12 hand-designed algorithms across the whole
test matrix (rank 1 = best of 13). Full tables:
[results/variant_study.md](results/variant_study.md) and
[results/fugu_variants.md](results/fugu_variants.md).

**Predictor accuracy** (median error of the predicted download time, next
segment; lower is better). *Puffer* is a real day of Puffer downloads
(2025-09-29) that no model trained on.

| Predictor | Seen networks | Unseen networks | Real Puffer |
|---|---|---|---|
| Fugu-lite, published | 9.5% | 11.8% | 159.7% |
| tuned (256 units, lr 0.001) | 10.7% | 13.8% | 261.1% |
| one model per lookahead step | 9.3% | 14.0% | 312.8% |
| trained on Puffer only | 92.7% | 94.0% | 17.7% |
| trained on simulator + Puffer | 10.8% | 15.1% | 17.9% |
| harmonic mean (no learning) | 13.5% | **10.1%** | 20.4% |

All on simulator 0.3.0, with every predictor retrained on it. The tuned
setting is the one with the lowest validation cross-entropy in a 3 × 3
grid of width and learning rate; on 0.2.0 that was 64 units and 0.003.

**Streaming** (mean rank of 13, seen → unseen network types):

| Variant | VOD | Live | Low-latency live |
|---|---|---|---|
| Fugu-lite, published model, version 1 (no floor) | 2.3 → 5.3 | 2.3 → 5.8 | 4.7 → 6.0 |
| Fugu-lite, 0.5 floor (`@2`) | 2.3 → 5.2 | 2.2 → 5.7 | 6.3 → 6.7 |
| Fugu-lite, chunk-aware 0.5 floor (`@3`) | 2.3 → 5.2 | 2.2 → 5.7 | 4.6 → 6.1 |
| **Fugu-lite, chunk-aware 0.9 floor (published, `@4`)** | **2.2 → 3.1** | 2.2 → 3.7 | 4.2 → 4.9 |
| Fugu-lite, tuned predictor | 2.3 → 5.4 | 2.5 → 6.8 | 5.0 → 6.8 |
| Fugu-lite, per-step predictors | 2.2 → 5.3 | 1.9 → 5.8 | 4.4 → 6.2 |
| Fugu-lite, Puffer predictor | 11.3 → 11.6 | 12.6 → 11.5 | 12.7 → 11.1 |
| Fugu-lite, mixed predictor | 2.5 → 4.4 | 2.3 → 5.4 | 6.0 → 9.2 |
| Fugu-lite, hedged | 2.5 → 4.8 | 2.2 → 4.9 | 4.4 → 6.8 |
| Pensieve, published | 3.2 → 4.8 | 2.4 → 5.2 | 2.4 → 3.5 |
| **Pensieve, tuned** | 2.6 → 3.4 | **1.8 → 2.8** | **2.0 → 2.7** |
| Pensieve, convolutional | 3.3 → 4.3 | 2.2 → 4.0 | 2.2 → 3.4 |

Every variant is trained on simulator 0.3.0 and run on 0.3.1 (the two
differ only on lossy long paths and handovers, which no variant trained
on).
The Fugu-lite variants other than the floors run as version 1, without a
floor. Full QoE tables, including the worst network and the unseen CDN and
protocol costs: [results/variant_study.md](results/variant_study.md).

1. **The simulator-trained predictor fails on real downloads.** It is off by
   160% on real Puffer data, against 20% for the harmonic mean. Tuning makes
   it worse there (261%). This is the clearest simulation-vs-reality gap in
   the bench.
2. **Training on real data fixes the predictor on real data, not the
   streaming.** The Puffer-only and mixed predictors are best on real data
   (17.7% and 17.9%). The Puffer-only one has never seen the simulator's
   networks and ranks last. On 0.3.0 the mixed one is also worse than the
   published predictor in simulation (15.1% against 11.8% on unseen
   networks) and streams worse in low-latency live (rank 9.2 unseen).
   (On 0.2.0 it matched the published predictor in simulation.)
3. **Better prediction does not mean better streaming.** Every predictor
   without a floor collapses on GEO satellite with 1% loss: VOD QoE −34
   (published), −60 (tuned), −47 (per-step), −13 (mixed) and −70
   (Puffer-only), where version 4 scores −0.57 and RobustMPC −0.44. (On
   simulator 0.3.0, which made that link slower: −72, −157, −174, −62 and
   −202.)
4. **The tighter floor beats hedging and the 0.5 floor.** The hedged
   Fugu-lite hands the decision to RobustMPC whenever its predictor has
   recently been worse than the harmonic mean (36% of decisions); it cuts
   the GEO + loss loss from −34 to −3.8 and lifts VOD mean QoE from −0.32
   to 1.35. The 0.5 floor cuts it to −7.1 and gives 1.09, with no second
   algorithm running alongside. (On 0.3.0 the 0.5 floor beat hedging: −4.6
   against −19 there, 1.22 against 0.74 overall; with the link less
   extreme, hedging now does better.) The 0.9 floor (`@4`) gives the best
   Fugu-lite on every column: VOD QoE 1.61, unseen VOD rank 3.1, and the
   smallest CDN and protocol costs (slow origin −0.82, no keep-alive
   −0.48). Its fraction was chosen on validation instances that include
   unseen network types, so its unseen ranks are less clean a test than
   the others'.
5. **Tuned Pensieve is the best variant.** More exploration during training
   (entropy bonus 0.1 → 0.01, learning rate 0.001) raises its validation
   score from 1.52 to 1.64 and improves every rank. Its mean QoE is the
   highest in the study in live and low-latency live (1.76, 1.14) and close
   to the best in VOD (1.57, against 1.61 for Fugu-lite `@4`). The
   convolutional version, closer to the paper, is no better (1.67 in
   live).

Pensieve tuning grid on simulator 0.3.0 (best validation score; the
published setting, learning rate 0.0003 with entropy 0.03 → 0.003, scores
1.523):

| Learning rate | Entropy bonus | Score |
|---|---|---|
| 0.0001 | 0.1 → 0.01 | **1.647** |
| 0.001 | 0.1 → 0.01 | 1.640 |
| 0.0003 | 0.1 → 0.01 | 1.638 |
| 0.001 | 0.03 → 0.003 | 1.579 |
| 0.0001 | 0.03 → 0.003 | 1.512 |

The three settings with the larger entropy bonus are within 0.01 of each
other, so the tuned model keeps the setting chosen on 0.2.0 (learning rate
0.001; 1.796 there, also the best on 0.2.0). The entropy bonus matters; the
learning rate, within this range, does not.

# Validation: real TCP and QUIC

The chunk-level simulator models loss, reordering, RTT and protocols with
formulas. The packet-level layer (`abrbench/packet/`) runs the same
algorithms over real HTTPS/1.1 (Linux TCP Cubic) and HTTP/3 (aioquic) in a
Docker container, through netem (delay, loss, reordering) and a token-bucket
bottleneck that follows the bandwidth trace in real time. 108 sessions: 6
algorithms × 18 network/protocol cases, VOD, every request a CDN hit, none
failed. Full table: [results/packet_vs_sim.md](results/packet_vs_sim.md).

![Packet-level vs simulator](results/packet_vs_sim.png)

| What simulator 0.2.0 assumed | Real TCP / QUIC | Verdict on 0.2.0 | Calibrated 0.3.0 |
|---|---|---|---|
| Clean links (step drop, Markov, outage, 200 ms RTT, competing flow, bufferbloat): a download gets the whole link | 0.97–0.98 of the link | **Holds** | 0.97–0.98 |
| 1% loss: Cubic gets 0.52 of the link (Mathis formula) | 0.68 | Too pessimistic | 0.67 |
| 3% loss: 0.30 | 0.35 | Close | 0.35 |
| 5% reordering costs a tenth of 5% loss: 0.75 of the link | 0.39 over TCP, 0.12 over HTTP/3 | **Too optimistic** | 0.40 and 0.11 |
| GEO satellite (600 ms RTT): full link once the connection is open | 0.60; startup 3.9 s against 2.1 s | **Too optimistic** | 0.60; startup 3.8 s |
| HTTP/3 vs HTTP/1.1: within ±0.1 QoE | −1.10 with reordering, +0.95 on GEO | **Wrong in both directions** | −1.20 and +1.01 |
| No keep-alive on GEO: −2.2 QoE | −3.3 | Too mild | −4.5 (now too harsh) |
| BBR is not loss-capped: gain only on random loss (+0.38 on the sample) | +0.40 on average in a Linux VM; also +0.76 on GEO satellite, +1.02 with reordering, −0.38 with a deep shared queue | **Average holds; per network, misses gains and a cost** | +0.41; +0.96, +0.85, −0.30 |

The last column is the calibrated model of the next sections. It was fitted
to these same sessions, so this table shows the fit, not a test; the
held-out test is under [Calibrated transport
model](#calibrated-transport-model-030).

Rank agreement between the two layers is moderate: Kendall tau +0.50 on
average on 0.2.0 and +0.59 on 0.3.0 (6 algorithms; 1 = same order). By
algorithm, RobustMPC and Pensieve do best at packet level (both 1.49 QoE).
**Fugu-lite does worst** at packet level (0.63, 13.8 s of stalls). Simulator
0.2.0 put it at 1.50 with 7.4 s of stalls; its predictor learned the
simulator's download times, and real TCP doesn't produce them. (These
sessions were played by the models trained on simulator 0.1.0, and are
re-simulated with the same models.) The
calibrated simulator puts it at 0.28 with 18.9 s of stalls, now harsher than
reality, but in the same last place.

## Simulator fix (0.2.0)

The packet-level check found one bug. In bursty loss the simulator stalled
63 s per session against 0.06 s in reality: a download's loss cap was frozen
at the moment the request was sent, so a request sent during a loss burst
stayed slow after the burst ended. From version 0.2.0 the cap follows the
loss state through the transfer. The whole matrix was rerun; 2,493 of 30,228
results changed, all on networks with loss. The one finding that changed:
Fugu-lite's 76 s of stalls on bursty loss (Part 3) came from the bug.

## Calibrated transport model (0.3.0)

The checks above showed where the simulator's transport formulas were wrong.
Simulator 0.3.0 replaces them with a model fitted to the real sessions:
26,222 downloads from 567 packet-level sessions (the TCP/QUIC sample, the
BBR pairs and the Fugu runs). Each real download has a known start, size and
duration, on a network the simulator can rebuild exactly. So each one is
compared with the time the simulator predicts for the same bytes from the
same moment, whichever algorithm chose them. Sessions are split in two
halves by a hash: parameters are fitted on one half, and every error below
is on the other. Model: `abrbench/sim/transport.py`; fit and report:
`abrbench/packet/calibrate.py`; full report:
[results/calibration.md](results/calibration.md).

![Calibration: real downloads and sessions against both simulator versions](results/calibration.png)

What real TCP and QUIC do, and what the model now does:

| Mechanism | Real TCP / QUIC | 0.3.0 model |
|---|---|---|
| Header overhead | Downloads get 97.5% of a clean link with Cubic, 96.8% with BBR, 93.7% over aioquic (1,200-byte packets) | A goodput efficiency per transport (0.2.0: 100%) |
| Random loss | Linux Cubic does better than the Mathis formula: 1.30× at 1% loss, 1.13× at 3% | Cap 0.96 × MSS / RTT × p^−0.61 (Mathis: 1.22 × p^−0.5), fitted at 80 ms; 1.38× on a new connection; aioquic 0.87 × MSS / RTT × p^−0.61. From 0.3.1 the 1 / RTT becomes (80 ms / RTT)^0.52 / 80 ms for Cubic, fitted on GEO + 1% loss |
| Reordering (5%, netem) | Costs Cubic as much as 2.4% loss and aioquic as much as 12%; BBR loses a quarter of its rate | Reordering counts as 0.48× (Cubic), 2.38× (aioquic) and 4.91× (BBR) its rate of extra loss (0.2.0: 0.1×) |
| Long RTT (600 ms GEO) | Cubic's window settles near 128 packets, 0.6 of what the link needs, and stays there: packets in flight equal the window. BBR and aioquic fill the link. | A 128-packet window ceiling for Cubic over TCP |
| New connections | The first segment is 2.0× slower than the link allows at 200 ms RTT; a new connection per request on GEO is 6.3× slower | Slow start: 10-packet initial window, doubling every RTT (not fitted) |
| Outages | A download resumes 0.9 s after a 1 s outage ends and 1.4 s after a 2 s one: the retransmission timer backs off while the link is down | Timeout RTT + 0.13 s, doubling; sending resumes at the first timeout after the link returns, from one packet |
| A competing Cubic flow, queue of one RTT | Cubic gets 0.55 of the link, BBR 0.82 | A share per transport and queue depth (0.2.0: 0.5 for both) |
| A competing Cubic flow, 400 ms queue | Cubic gets 0.64, BBR 0.42; requests wait behind 17% (Cubic) and 35% (BBR) of the queue | (0.2.0: 0.5 for both; Cubic's requests waited the full 400 ms, BBR's a quarter) |

On the held-out half:

| Held-out downloads | Error, 0.2.0 | Error, 0.3.0 |
|---|---|---|
| GEO satellite, Cubic | 67% | 8% |
| GEO satellite, a new connection per request | 530% | 9% |
| 5% reordering: Cubic / HTTP/3 / BBR | 92% / 540% / 35% | 17% / 13% / 9% |
| 1% loss: Cubic / no keep-alive | 29% / 70% | 19% / 8% |
| 3% loss, Cubic | 23% | 23% |
| BBR against a competing flow | 64% | 8% |
| Downloads across an outage (1 s and 2 s) | 19–24% | 1–2% |
| *Not used for fitting:* first segment at 200 ms RTT / on GEO | 100% / 673% | 6% / 15% |
| *Not used for fitting:* across a 4G outage | 16% | 5% |
| *Not used for fitting:* bursty loss, 15 s outage, oscillation, step up, RTT jitter | 2–3% | 1–2% |

| Held-out sessions (240), mean absolute error | QoE | Bitrate | Stall |
|---|---|---|---|
| Simulator 0.2.0 | 0.33 | 289 kbps | 0.77 s |
| Calibrated (0.3.0) | **0.14** | **75 kbps** | **0.60 s** |
| Two real runs of the same case (132 pairs) | 0.12 | 60 kbps | 0.88 s |

1. **The calibrated simulator is about as close to a real session as a
   second real run is.** The session errors are near the gap between two
   real runs of the same case, which no deterministic simulator can beat. On
   step drops, two real runs differ by 6 s of stall on average.
2. **The worst errors were in the transport, not the ABR logic.** The GEO
   satellite and reordering cases were off by up to 6×; fixing three
   mechanisms (Cubic's window ceiling, slow start, reordering as loss) brings
   them within about 20%.
3. **The mechanisms carry over to conditions not used for fitting.** Slow
   start has no fitted parameter and fixes the first segment at 200 ms RTT
   (100% → 6%); the timeout backoff, fitted on 1 s and 2 s outages, fixes
   downloads across 4G outages (16% → 5%).
4. **BBR's gain per network now follows reality** (all 88 pairs: real, 0.2.0,
   0.3.0): deep shared queue −0.38, +0.05, −0.30; GEO satellite +0.76, 0,
   +0.96; reordering +1.02, +0.64, +0.85; competing flow +0.26, 0, +0.24. The
   average stays right (+0.40, +0.38, +0.41).
5. **Not better everywhere.** At 3% loss the median is now right (real ÷
   predicted 1.04, was 0.91), but single downloads still vary by 23%. The
   first segment with BBR is 13–14% too slow (BBR's start-up grows faster
   than doubling). On ramp-down and real 4G
   traces the error grows slightly (6% → 9%, 3% → 5%): the testbed's rate
   limiter refills a 20 kB burst at every rate change, which the simulator
   rightly does not copy.

What changed in the test matrix (30,228 runs and 11 algorithms at the time, rerun on 0.3.0; the 0.2.0
results are reproduced exactly by `--transport legacy`):

- **Rankings barely move:** every algorithm's mean rank changes by at most
  0.6. One lead changes: in VOD, RobustMPC (2.7) now ranks ahead of
  Fugu-lite (2.7 → 3.0). Fugu-lite's predictor learned the old simulator's
  download times; the new ones cost it, as real TCP did, by less. (These
  are the models trained on 0.1.0. Retrained on 0.3.0, Fugu-lite ranks 3.5
  and RobustMPC 2.6, and with the floor of `fugu_lite@3` 3.2; see
  [Retraining on the calibrated simulator](#retraining-on-the-calibrated-simulator).)
- **Per network, the effects follow the measurements** (VOD, mean over
  algorithms, 0.2.0 → 0.3.0): GEO satellite QoE 1.33 → 0.36 (Cubic's
  ceiling); 5% reordering 1.10 → 0.20; 1% loss 0.60 → 0.95 and 3% loss
  −0.07 → 0.11 (Cubic copes better than Mathis); 15 s outage stall
  1.7 → 4.7 s and 2 s outage 0.14 → 0.30 s (timeout backoff).
- **One network is an extrapolation:** GEO with 1% loss combines the loss
  response (fitted at 80 ms only) with a 600 ms RTT. Its stalls fall from
  57 s to 21 s per session, because the download rate sits near the lowest
  bitrate and small changes in the formula swing it. This one network makes
  the matrix's average stall time drop by about half; without it, stall
  times change by a few tenths of a second. It has since been measured on
  real TCP (see the [held-out check](#held-out-check-real-tcp-after-calibration)):
  real Cubic sessions stall 17 s, so 0.3.0 (27 s) is still too pessimistic
  there, though much closer than 0.2.0.

## Simulator 0.3.1: long lossy paths and handovers

The [held-out check](#held-out-check-real-tcp-after-calibration) found two
places where 0.3.0 was still wrong. 0.3.1 fixes both; nothing else in the
model changed.

1. **Cubic under loss on a long path.** 0.3.0's loss cap was Mathis's
   formula, rate ∝ 1 / (RTT·√p), fitted at 80 ms. Cubic grows its window
   with elapsed time rather than once per round trip, so on a 600 ms GEO
   path its rate falls much less than 1 / RTT. 0.3.1 adds one exponent,
   rate ∝ (80 ms / RTT)^e, fitted on half of the GEO + 1% loss Cubic
   downloads: e = 0.52, close to a square root. BBR and the 0.2.0 model keep
   e = 1.

   | GEO + 1% loss, Cubic downloads | n | Error 0.3.0 | Error 0.3.1 | Real ÷ predicted, 0.3.0 | 0.3.1 |
   |---|---|---|---|---|---|
   | Fit half | 548 | 161% | 39% | 0.38 | 1.01 |
   | Test half | 603 | 170% | 40% | 0.37 | 0.98 |

   The tail matches too: the 95th percentile download takes 6.6 s real and
   6.4 s predicted. Single downloads still vary by about 40%, because at
   600 ms a handful of losses decide each one. All other calibration figures
   are unchanged: every earlier lossy network ran at about 80 ms, where the
   new term is 1. ([results/calibration.md](results/calibration.md))

2. **Handover: a testbed bug and a simulator bug.**
   - **Testbed:** Python's `http.client` returns a response body cut off by
     a broken connection as if it were complete. The client counted the
     segment in flight at the handover as downloaded, so the real sessions
     missed the retry. The client now counts bytes, treats a short body as
     a failure and retries, as a browser does. The 24 handover sessions
     were rerun.
   - **Simulator:** when a handover broke a download, the model recorded it
     as one long download from the original request, so the player's
     throughput estimate treated the outage as slow delivery. It now records
     the retry as the response, starting after the outage, as a real player
     sees it.
   - Wi-Fi → LTE now stalls 5.1 s real and 4.7 s simulated (0.3.0: 2.4 s
     real, 0.1 s simulated).

**What changed in the matrix:** only the rows on `geo_loss_1pct` and the
two handover networks (1,060 of 40,320 runs). Mean QoE on GEO + loss rose
by 3.9 in VOD, 2.8 in live and 6.5 in low-latency live, because Cubic now
carries about 0.8 Mbps there instead of 0.3. Mean ranks over the whole matrix
move by at most 0.15 (Fugu-lite in live). Part 2 and Part 3 use 0.3.1; the parts where a number
moved say so.

## BBR on real TCP

Docker Desktop's Linux kernel has no BBR, so this check runs the same
testbed in an Ubuntu 24.04 VM (Lima, kernel 6.8 with `tcp_bbr`;
configuration in `abrbench/packet/lima-bbr.yaml`). Every session is played
twice, with the video server's TCP on Cubic and on BBR; the client and the
competing flow stay on Cubic. 11 networks × 8 algorithms (the six above plus
the other two buffer-based rules, BBA-0 and BOLA) × 2 seeds, plus GEO
satellite with 1% loss (8 algorithms × 2 seeds): 192 pairs, none affected
by host pauses. The calibrated simulator (0.3.0) was fitted partly to the
88 seed-0 pairs; the 104 others were measured afterwards and never used for
fitting. Full report: [results/packet_bbr.md](results/packet_bbr.md).

| Network | Real gain, BBR − Cubic | Simulator 0.3.1 | Share of the link a download gets, Cubic → BBR |
|---|---|---|---|
| GEO satellite + 1% loss (seeds 0–1; half the Cubic downloads were used to fit 0.3.1) | **+3.00** | +2.31 (0.3.0: +4.67) | 0.20 → 0.82 |
| 3% loss | +1.80 | +1.68 | 0.34 → 0.95 |
| 5% reordering | +1.06 | +0.91 | 0.39 → 0.72 |
| 1% loss | +0.90 | +0.77 | 0.66 → 0.96 |
| GEO satellite | +0.84 | +1.00 | 0.60 → 0.96 |
| Bursty loss | +0.45 | +0.25 | 0.97 → 0.96 |
| Competing flow (queue of one RTT) | +0.28 | +0.28 | 0.97 → 0.93 |
| Markov, short outage, 200 ms RTT, step drop | −0.15 to −0.07 | −0.04 to −0.02 | about the same |
| Bufferbloat (400 ms queue, competing Cubic flow) | **−0.35** | −0.28 | 0.97 → 0.96 |
| **Seed 0, 88 pairs** (used for fitting) | +0.40 (+0.27 to +0.54) | +0.41 | |
| **Seed 1, 88 pairs** (held out) | **+0.43** | +0.41 | |
| **All 192 pairs** | **+0.63** (+0.47 to +0.83) | +0.57 (+0.45 to +0.69); 0.3.0: +0.77 | |

The other rows are the same on 0.3.0 and 0.3.1.

| Algorithm | Real gain (95% CI), all 192 pairs | Simulator 0.3.1 (0.3.0) |
|---|---|---|
| fugu_lite (`@1`, the model the testbed has always run) | +1.32 (+0.40 to +2.56) | +0.89 (+0.95) |
| bba0 | +0.67 (+0.27 to +1.13) | +0.60 (+0.81) |
| pensieve | +0.66 (+0.32 to +1.05) | +0.57 (+0.79) |
| robust_mpc | +0.61 (+0.30 to +0.94) | +0.58 (+0.82) |
| dashjs-dynamic | +0.53 (+0.27 to +0.81) | +0.55 (+0.76) |
| bola | +0.51 (+0.24 to +0.81) | +0.46 (+0.69) |
| bba-pensieve | +0.43 (+0.18 to +0.70) | +0.48 (+0.70) |
| throughput | +0.32 (+0.13 to +0.54) | +0.41 (+0.61) |

1. **The simulator's BBR gain holds on sessions it never saw.** On the
   held-out seed-1 pairs, real BBR adds +0.43 QoE and the calibrated
   simulator predicts +0.41 (0.2.0 predicted +0.38 for those 88 pairs). The
   average over all 192 pairs is higher (+0.63) only because GEO with loss,
   new here, adds a very large gain.
2. **Random loss is where BBR helps most.** Cubic treats each loss as
   congestion and gets a third to two thirds of the link; BBR keeps about
   95%. On GEO satellite with 1% loss, Cubic gets a fifth of the link and
   stalls 16 s per session; BBR gets 0.82 and stalls 1.6 s. Simulator 0.3.0
   overstated that gain (+4.67), because it overstated Cubic's stalls there;
   0.3.1 corrects Cubic's rate on long lossy paths and understates it a
   little (+2.31). Per algorithm, 0.3.1's predictions are within 0.1 of the
   real gains for seven of the eight (0.3.0 overstated all but Fugu-lite's by
   0.1–0.3).
3. **Long RTT and reordering help BBR too.** On the GEO link (+0.84)
   Cubic's window stays near 128 packets, about 0.6 of what the 600 ms path
   needs, and BBR's does not; with 5% reordering BBR gets 0.72 of the link
   against 0.39. The 0.2.0 model credited BBR only for random loss (GEO
   +0.00, reordering +0.64); the [calibrated model](#calibrated-transport-model-030)
   includes both.
4. **BBR loses with a deep shared queue, and the reason is its own
   in-flight cap.** With a 400 ms router queue shared with a Cubic bulk
   flow, BBR loses 0.35 QoE (seed 0 −0.38, seed 1 −0.33; the simulator
   predicts −0.28). The server's TCP state at the end of each download
   ([results/bbr_deep_queue.md](results/bbr_deep_queue.md)) shows why:

   | 400 ms queue, bulk flow on | Share of link | Smoothed RTT | Min RTT | cwnd | cwnd-limited share |
   |---|---|---|---|---|---|
   | Cubic | 0.66 | 431 ms | 80 ms | 84 packets | 0.66 |
   | BBR | **0.43** | 419 ms | 80 ms | 74 packets | **0.62** |

   BBR caps the data it keeps in flight at about twice its estimate of the
   path's bandwidth × minimum RTT. Its minimum RTT stays at the empty-queue
   80 ms, but the Cubic flow keeps the queue full, so every packet waits
   about 400 ms. A window sized for 80 ms then covers only about 0.6 of the
   link at the real 419 ms, and BBR's downloads get 0.43 of it. Cubic's
   window has no such cap: it grows until loss, so it holds its share. With
   a queue of one RTT the cap is not reached (BBR 0.83 of the link against
   Cubic's 0.54), which is why BBR gains there. This is the known
   BBRv1 behaviour against loss-based flows in deep buffers; Linux 6.8 ships
   BBRv1.
5. **Every algorithm gains,** from +0.32 for the throughput rule to +1.32
   for Fugu-lite, whose gain comes mostly from GEO with loss. The three
   buffer-based rules gain +0.43 to +0.67, in the same range as the
   throughput-based and hybrid ones, so BBR helps buffer-based ABR as much
   as the others. With two seeds every interval now excludes zero; the
   intervals still overlap, so the order between algorithms is not settled.

## Held-out check: real TCP after calibration

After the calibration, 424 more sessions were run in the same VM testbed
and never used for fitting. They add a second seed of the TCP/QUIC sample,
and three conditions never measured before: GEO satellite with 1% loss,
LTE ↔ Wi-Fi handover, and CDN misses. Each is compared with the simulator on
the same case and seed, with the calibrated model and with 0.2.0. Full
report: [results/packet_heldout.md](results/packet_heldout.md).

The tables show simulator 0.3.1, which fixed the two problems this check
found ([Simulator 0.3.1](#simulator-031-long-lossy-paths-and-handovers)).
0.3.1 fitted one parameter on half of the GEO + loss Cubic downloads, so
that case is only half held out. The handover sessions were rerun after a
testbed fix; the 0.3.0 numbers are in brackets.

- **Handover:** at the switch the client's TCP connection breaks, as a
  browser's does when its IP address changes, and the request in flight is
  retried on a new connection, with every packet dropped during the 1.5 s
  outage.
- **CDN misses:** the test server delays each miss and, for the slow origin
  and the overloaded edge, paces its response, using the simulator's own
  seeded draws for hits and misses.

| Held-out sessions, mean absolute error | Sessions | QoE, 0.2.0 | QoE, 0.3.1 (0.3.0) | Stall, 0.2.0 | Stall, 0.3.1 (0.3.0) |
|---|---|---|---|---|---|
| Second seed, handover, CDN, BBR (all but the two below) | 374 | 0.31 | **0.13** (0.14) | 0.57 s | **0.48 s** (0.54) |
| GEO + 1% loss, and GEO with a new connection per request | 50 | 4.17 | **1.03** (1.86) | 41.8 s | **8.8 s** (18.9) |
| All | 424 | 0.76 | **0.24** (0.34) | 5.43 s | **1.46 s** (2.70) |

| New condition | Sessions | QoE real | Simulator 0.3.1 (0.3.0) | Simulator 0.2.0 | Stall real / 0.3.1 | Bitrate real / 0.3.1 |
|---|---|---|---|---|---|---|
| GEO + 1% loss, Cubic | 28 | −1.54 | −0.25 (−2.59) | −7.67 | 17.2 / 4.2 s | 663 / 576 kbps |
| … without Fugu-lite `@1` | 24 | −0.25 | 0.09 | −7.58 | 2.4 / 0.1 s | 604 / 541 kbps |
| … Fugu-lite `@1` only | 4 | −9.24 | −2.29 | −8.23 | 105.6 / 28.8 s | 1013 / 788 kbps |
| GEO + 1% loss, BBR | 16 | 1.58 | 2.09 (2.09) | 2.31 | 1.6 / 0.5 s | 2387 / 2743 kbps |
| LTE → Wi-Fi | 12 | 2.85 (2.87) | 2.86 (2.78) | 2.85 | 0.0 / 0.0 s | 3059 / 3062 kbps |
| Wi-Fi → LTE | 12 | 1.52 (1.86) | 1.57 (1.92) | 1.68 | 5.1 / 4.7 s (2.4 / 0.1) | 2309 / 2324 kbps |
| Low CDN hit rate (markov, 1% loss) | 24 | 1.09, 1.47 | 1.07, 1.71 | 1.17, 1.26 | | |
| Slow origin (markov, 1% loss) | 24 | 0.63, 1.17 | 0.63, 1.39 | 0.56, 1.18 | | |
| Overloaded edge (markov, 1% loss) | 24 | 1.12, 1.33 | 1.10, 1.47 | 1.07, 1.21 | | |

1. **On ordinary conditions the calibrated simulator is as accurate on new
   sessions as on its own held-out half:** QoE error 0.13 on 374 sessions
   (0.14 on 0.3.0),
   the same as the calibration's held-out half and about the gap between two
   real runs of one case (0.12). The 0.2.0 model's error is twice as large.
2. **GEO satellite with loss: 0.3.0 was too pessimistic with Cubic; 0.3.1
   fixes the downloads but one algorithm still diverges.** On 0.3.0 real
   Cubic streamed 663 kbps against the simulator's 302, because its loss
   formula assumed Cubic's rate falls as 1/RTT. 0.3.1 matches the
   per-download times (see below). For five of the six algorithms the
   sessions now match closely (2.4 s of stalls real, 0.1 s simulated).
   Fugu-lite `@1`, the unfloored model the testbed replays, overestimates
   the link and spirals into long stalls on both sides; the real spiral is
   deeper (106 s against 29 s), so the case's average is now too
   optimistic. That is a feedback loop in one algorithm, not a download-time
   error.
3. **Handover now matches.** The connection count (2 per session) and the
   retry matched from the start, but on 0.3.0 the Wi-Fi → LTE stall didn't
   (2.4 s real, 0.1 s simulated). Both sides were wrong: the testbed counted
   a download cut off by the handover as complete, and the simulator
   recorded the retried download as if it had started before the outage.
   After both fixes the real sessions stall 5.1 s and the simulator 4.7 s.
4. **CDN misses match on the clean link and are slightly optimistic with
   loss.** Hit ratios and miss delays match the model's draws within a few
   ms (low hit rate 240 against 233 ms; slow origin 592 against 585 ms). On
   the Markov network the QoE matches within 0.03 for all three CDN
   problems; with 1% loss the simulator is 0.14–0.24 too optimistic, the
   same bias as 1% loss without CDN problems (+0.21).
5. **A second seed changes little.** Per-algorithm real QoE moves by
   0.04–0.19 between seeds (Fugu-lite −0.27), and the order is the same
   except that bba-pensieve and the throughput rule swap places. Fugu-lite (`@1`, the
   unfloored model the testbed runs) is lowest with both seeds (0.63 and
   0.36).

Emulation timing was at most 34 ms late in any session, and no session
failed.

## PIA, L2A and LoL+ on real TCP

The three rules added last were run in the same VM testbed: 162 sessions,
none used for fitting. In VOD, they ran on the 11-network HTTP/1.1 sample
with seeds 0 and 1, so they can be ranked against the eight algorithms of
the BBR runs (Cubic side) on the same cases. In low-latency live the
testbed now serves chunked segments in real time: one HTTP/1.1 request per
2 s segment, with the server releasing each 0.5 s chunk when it would
exist at the live edge, and the client timing each chunk as it arrives.
They ran on eight networks against three reference rules. Full report:
[results/packet_control.md](results/packet_control.md).

| Real TCP vs simulator 0.3.1 | Sessions | QoE error | Bitrate error | Stall error | Rank correlation |
|---|---|---|---|---|---|
| VOD, PIA, L2A and LoL+ | 66 | 0.15 | 77 kbps | 0.68 s | |
| VOD, all 11 algorithms | 242 | 0.14 | 70 kbps | 0.64 s | +0.64 |
| Low-latency live, 6 algorithms | 96 | 0.42 | 270 kbps | 1.94 s | +0.64 |

| Low-latency live | QoE real / sim | Bitrate kbps real / sim | Stall s real / sim | Switches real / sim | Latency s real / sim | Mean rank of 6, real / sim |
|---|---|---|---|---|---|---|
| dashjs-l2a | 0.24 / 0.88 | 1700 / 1977 | 7.6 / 5.8 | 20.4 / 11.2 | 3.68 / 3.50 | **2.5** / **2.3** |
| dashjs-dynamic | **0.72** / 0.80 | 1163 / 1716 | 1.7 / 4.5 | 4.3 / 7.2 | 3.19 / 3.45 | **2.5** / 2.6 |
| dashjs-lolp | 0.57 / **0.99** | 1053 / 1645 | 1.4 / 1.1 | 9.0 / 39.9 | 3.22 / 3.17 | 3.1 / 3.2 |
| throughput | 0.04 / 0.13 | 329 / 343 | 0.5 / 0.2 | 2.0 / 2.6 | 3.14 / 3.10 | 3.9 / 4.3 |
| pia | 0.01 / 0.29 | 1090 / 1246 | 8.0 / 7.3 | 1.7 / 1.8 | 3.48 / 3.41 | 4.0 / 3.8 |
| robust_mpc | −0.07 / 0.11 | 313 / 321 | 1.3 / 0.2 | 1.7 / 2.1 | 3.19 / 3.10 | 5.0 / 4.8 |

1. **In VOD the simulator is as accurate for the new rules as for the old
   ones** (QoE error 0.15 against 0.14 overall). Their real ranks among 11
   match the matrix: PIA mid-table (5.9), L2A and LoL+ near the bottom
   (7.5 and 8.8); the simulator puts them at 6.4, 6.5 and 8.2. The largest
   misses are L2A and LoL+ on loss and reordering, where the simulator is
   too optimistic (L2A with 5% reordering: 0.39 real, 1.07 simulated).
2. **In low-latency live the order holds but the simulator is more
   optimistic for the chunk-timing rules** (mostly a timing difference; see
   [The low-latency gap](#the-low-latency-gap-timing-not-the-rules)).
   **Details:** L2A, the dash.js hybrid and
   LoL+ lead on real TCP as in simulation, while the rules that time whole
   segments (throughput, RobustMPC) stay at the lowest level. The real
   dash.js-family rules stream 280–590 kbps less than simulated, and
   L2A's real QoE is 0.24 against 0.88: on a 200 ms RTT, with 1% loss and
   on GEO + loss its chunk measurements read lower than the model's. Live
   latency matches within 0.3 s.
3. **The matrix's "L2A is the best hand-designed rule in low-latency live"
   holds only as a tie.** On real TCP L2A and the dash.js hybrid share the
   best mean rank (2.5); by mean QoE the hybrid is ahead (0.72 against
   0.24), because L2A stalls 7.6 s per session.
4. **LoL+'s switching depends on how chunks are timed.** The same LoL+
   code switches 9 times per session on real TCP and 40 times in the
   simulator on the same cases. With the testbed's timing and the chunk
   delay added, the simulator gives 11
   ([The low-latency gap](#the-low-latency-gap-timing-not-the-rules)); which
   count a real dash.js would show is not settled here.
5. **PIA's late reaction is real:** it stalls 8.0 s per session on real
   TCP (7.3 s simulated), the most of the six, while holding a higher
   bitrate than the segment-timing rules.

Emulation timing was at most 42 ms late in any session, and no session
failed.

## The low-latency gap: timing, not the rules

In low-latency live the simulator streamed 280–590 kbps more than real TCP
for the rules that time each chunk. Two things explain most of it, both
about *when* chunks arrive and how that time is counted, not about the
rules. Analysis: `abrbench/packet/ll_gap.py`; full report:
[results/ll_gap.md](results/ll_gap.md).

**1. Chunks arrive later than the simulator says.** At the live edge the
player is ahead of the encoder: each chunk leaves the server when it exists
and needs at least the one-way delay to arrive. The simulator delivered it
the moment it existed. Replaying all 8,252 real low-latency downloads
through the simulator's transfer model, from their real first byte:

| Network (RTT) | Real end − predicted, no delay | With a 0.5 RTT delay per chunk | With 1 RTT |
|---|---|---|---|
| 80 ms paths (5 networks) | +0.04 to +0.10 s | −0.00 to +0.06 s | −0.04 to +0.02 s |
| 200 ms RTT | +0.25 s | +0.16 s | +0.06 s |
| GEO satellite (600 ms) | +0.80 s | +0.50 s | +0.24 s |
| GEO + 1% loss | +0.49 s | +0.37 s | +0.16 s |

**Why 1 RTT fits, and what is left.** The testbed puts the whole RTT on
the data direction (netem on the server's egress; ACKs come back at once),
so in the testbed a chunk's one-way delay *is* a full RTT. The 1 RTT column
is the testbed's own one-way delay, not an extra round trip. On a real
network, with the delay split between both directions, 0.5 RTT is right.

What is left on long paths (+0.06 s at 200 ms, +0.24 s on GEO) has two
causes, separated with the server's TCP_INFO snapshots, taken when each
request arrives and just before the server writes its 96-byte trailer
(section 3 of the report):

- **Nagle's algorithm in the test server (a testbed artefact).** When the
  last chunk is already on the wire, the trailer goes out as a separate
  small packet while the chunk's own last small packet is unacknowledged,
  and Nagle holds it until that ACK. At 200 ms, downloads where that
  happened end a median +0.34 RTT after their physical minimum. Downloads
  where part of the chunk was still queued, so the trailer joined it,
  end −0.11 RTT. On GEO the window (120 packets) always sends the whole
  chunk at once, and chunks come faster than the RTT, so each chunk's last
  packet also waits for the previous chunk's ACK: +0.43 RTT. Together these
  match what the 1 RTT replay left over (0.34 × 0.2 s ≈ 0.07 s against
  +0.06 s; 0.43 × 0.6 s ≈ 0.26 s against +0.24 s). Production servers turn
  Nagle off (nginx: `tcp_nodelay on`).
- **Slow start after idle (real Linux behaviour).** On 80 ms paths the
  connection idles between chunks longer than its retransmission timeout
  (about 0.3 s), and Linux restarts its window. With no loss on these
  networks, the window fell from 20–24 packets at the request to 10–12 (the
  initial window is 10) in 59–87% of live-edge q0 downloads. A q0 chunk
  (13 packets) then needs a second round trip: those downloads end +0.38 to
  +0.43 RTT after their physical minimum, against −0.27 without a restart.
  On the 200 ms and GEO paths the timeout is longer than the gap between
  chunks, and the window mostly held (restarted in 0–17% of downloads).
  Restart after idle is on by default (`net.ipv4.tcp_slow_start_after_idle`);
  servers tuned for streaming often turn it off.

**Confirmed on a clean testbed.** The evidence round reran low-latency live
with Nagle off in the server, the RTT split between both directions and
chunks timed from their first bytes (114 sessions,
`results/packet_evidence.jsonl`). Live-edge downloads at the lowest quality
now end, after their last chunk exists:

| Path | Slow start after idle | Floor (5th pct) | Median | Window restarted |
|---|---|---|---|---|
| 80 ms | off | 0.51 RTT | 0.58 RTT | 0% |
| 80 ms | on (Linux default) | 1.51 RTT | 1.57 RTT | 50% |
| 200 ms | on | 0.54 RTT | 1.54 RTT | 25% |
| GEO (600 ms) | on | 0.50 RTT | 0.51 RTT | 0% |

With Nagle gone only the one-way delay (0.5 RTT) is left, plus one round
trip where the window restarts. On the clean testbed the rules that time
chunks from their first bytes choose higher bitrates (2,500–2,900 kbps on
the 200 ms and short-outage paths, against 1,400–2,500 before), win on steady paths and stall
heavily on variable ones; see
[Evidence](#evidence-what-real-sessions-confirm) and the by-network table
in [results/confirmed.md](results/confirmed.md).

**2. The testbed client timed chunks from when they exist.** To leave out
the idle wait for the encoder, the client counted each chunk's transfer
from the later of the previous chunk's end and the moment the chunk exists.
That also counts the delay above as transfer time, so its throughput
estimates are low on long paths. The simulator, with no delay, counted
the same way, so the two only differ once the delay exists. Real dash.js
times each chunk from its first byte, which leaves the delay out.

With both effects (chunks arriving 1 RTT after they exist, timed as the
testbed client timed them), the simulator reproduces the real sessions:

| Simulator variant, 96 low-latency sessions | QoE error | Bitrate error | Switch error |
|---|---|---|---|
| As published | 0.42 | 270 kbps | 7.9 |
| One-way delay, timed from first byte (dash.js) | 0.41 | 263 kbps | 9.2 |
| One-way delay, timed as the testbed client | 0.36 | 160 kbps | 4.8 |
| 1 RTT, timed as the testbed client | **0.31** | **101 kbps** | **3.6** |

| 1 RTT, timed as the testbed client | Bitrate kbps real / sim | Switches real / sim |
|---|---|---|
| dashjs-dynamic | 1163 / 1226 (published sim: 1716) | 4.3 / 3.9 |
| dashjs-lolp | 1053 / 1143 (1645) | 9.0 / 11.2 (39.9) |
| dashjs-l2a | 1700 / 1659 (1977) | 20.4 / 8.9 |

What this means:
1. **Most of the gap is how the testbed measured, not what the rules do.**
   The real sessions chose lower bitrates because the testbed client's
   throughput estimate counted the chunks' travel time as transfer time.
   A player that times chunks from their first byte, as dash.js does,
   would mostly not see that, so the testbed's low-latency bitrates are
   probably pessimistic for those rules. Of the two remaining causes,
   slow start after idle (real, on 80 ms paths at the lowest quality)
   would lower a first-byte estimate too; the Nagle delay (a testbed
   artefact, on long paths) only delays the last chunk's end.
2. **LoL+'s switching is sensitive to the same timing.** Timed as the
   testbed client timed it, the simulator's LoL+ switches 11 times (real 9);
   timed from the first byte, 40–49 times.
3. **L2A is still off:** even in the best variant the real L2A stalls 7.6 s
   per session against 4.2 s, and switches 20 times against 9, so its real
   QoE is 0.24 against 0.78. That part is not explained.
4. **The published simulator is unchanged.** Both effects are analysis
   switches in `abrbench/sim/player.py`, off by default
   (`CHUNK_DELAY_RTT`, `CHUNK_TIMING_FROM_PRODUCTION`). Adding the one-way
   delay alone, the physically certain part, barely changes results when
   chunks are timed from their first byte (QoE error 0.42 → 0.41).
   For a real network the physically right setting is 0.5 RTT; the 1 RTT
   that fits here is specific to this testbed. The clean testbed above
   confirms both causes directly.

### Why the simulator misses first-byte-timing stalls

On the clean testbed the rules that time chunks from their first byte
(dash.js hybrid, L2A, LoL+) stall 17.8 s per session; the simulator gives
3.9 s. The cause is how chunk throughput gets measured, not the network
(`results/first_byte_gap.md`, from `abrbench/packet/fb_gap.py`):

1. **The transport model is fine.** Replaying each real session's quality
   choices in the simulator gives 17.2 s of stalls against 17.8 s real
   (markov 23.5 / 20.3, step drop 18.2 / 18.0). Only GEO with loss is off
   (59 / 70 s).
2. **The real sessions pick higher.** With the real choices replayed, the
   rule picks a lower quality from the simulator's inputs than the real
   session did in 38–74% of decisions on markov, step drop and GEO with
   loss; almost never the reverse. Jittering simulated download times by 3%
   doesn't cover the gap: in 35 of 42 stalling sessions the real one stalls
   more than every jittered run. It is a bias, not chaos.
3. **Two measurement effects make small chunks look fast.**
   - **TLS records.** Over HTTPS a read returns only after a whole TLS
     record (up to 16 KB) has arrived and been decrypted, so the player
     stamps a chunk's start only after its first 16 KB. A 0.5 s chunk at
     the lowest quality (300 kbps) is 19 KB, so most of it is already in
     and its measured throughput is several times the link's. A browser
     reading a fetch() stream over TLS has the same limit, and many
     servers send 16 KB records.
   - **The tbf burst.** The testbed's bottleneck saves up to 20 KB while
     the link is idle between chunks and lets them through at once. This
     one is a testbed artefact; a real bottleneck link serialises at its
     rate.

Both effects are analysis switches in `abrbench/sim/player.py`
(`TLS_RECORD_BYTES`, `TBF_BURST_BYTES`), off by default. Mean |QoE error|
and bias (simulated − real) against the 96 sessions:

| Rule | Current | + TLS record | + TLS record + tbf burst |
|---|---|---|---|
| dash.js hybrid | 1.51 (+1.39) | **0.46 (−0.01)** | 0.57 (+0.45) |
| L2A | 2.18 (+2.16) | **0.71 (+0.46)** | 0.87 (+0.85) |
| LoL+ | 1.10 (+0.90) | 2.32 (−1.96) | 2.03 (−1.44) |
| PIA, RobustMPC, throughput rule | 0.21–0.51 | unchanged | unchanged |

The TLS record closes the gap for the dash.js hybrid and L2A but makes
LoL+ much worse: in the simulator LoL+ then chases the inflated samples
and stalls 25 s per session, while the real LoL+ stalls 9 s. That part is
not explained, so no single setting fits all three rules.

**Decision.** The gap can't be closed with one model, so for low-latency
live with rules that time chunks from their first byte, **the testbed
results are the results** ([results/confirmed.md](results/confirmed.md)).
The simulator stays as published for them and its low-latency numbers for
those three rules are marked simulator-only. The TLS record effect is also
the likeliest reason the real dash.js in Chrome stalled about twice as long
as the simulator on the low-latency stream.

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
| dash.js 5.3.0 (DASH-IF, 4 s) | Markov | 1378 / 1024 | 0 / 0 (0) | 73–77% |
| | step drop | 1587–1742 / 1596 | 0 / 0 (**9.4**) | 93–97% |
| | oscillation | 1846 / 1515 | 0 / 0 (0) | 97% |
| Shaka 5.3.10 (DASH-IF, 4 s) | Markov | 1161 / 873 | 0 / **0.5** (2.6) | 80% |
| | step drop | 1528 / 1512 | 0 / **1.6** (7.1) | 93% |
| | oscillation | 1513 / 1448 | 0 / 0 (0) | 97% |
| hls.js 1.7.5 (Mux, 10 s) | Markov | 2495 / 977 | 0 / 0 (12.0) | 83% (throttle leaked) |
| | step drop | 2149 / 1899 | 0 / 0 (0) | 92% |
| | oscillation | 1055 / 836 | 0 / 0 (0) | 100% (throttle leaked) |

All simulator columns are on 0.3.0. The dash.js report now stores the
stream's manifest and segment sizes, so it can be re-simulated offline; on
0.2.0 its bitrates were 1041, 1646 and 1578 kbps. The "before" stalls are
from 0.2.0.

1. **Quality choices mostly match:** 73–100% of segments are within one
   quality step of the model's choice, and average bitrates within about
   25% (dash.js and Shaka) when the throttle held. The models choose a
   little lower than the real players.
2. **Cancelling slow downloads closes most of the stall gap.** The real
   players never stall on these traces. Before the models cancelled slow
   downloads, they stalled 2.6–12.0 s on a sudden drop (and on Markov for
   Shaka and hls.js). With each player's own cancellation rule (dash.js
   AbandonRequestsRule, hls.js emergency abandonment, Shaka's progress
   samples and `shouldAbortCurrentRequest_`), dash.js and hls.js no longer
   stall, and Shaka stalls 0.5 s and 1.6 s. In the full matrix, though,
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
   that trace are then 92% within one step of the real player's (100% on
   0.2.0). hls.js also starts from the first variant listed in the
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

## dash.js L2A and LoL+ in low-latency live

The same setup, with dash.js 5.3.0 playing the DASH-IF low-latency test
stream (livesim2: three levels, 306–1,203 kbps; 8 s segments in 1 s chunks;
target latency 3.5 s from the stream's ServiceDescription). Each run turns
on one ABR rule (L2A, or LoL+ with its own catch-up mode), with the playback
rate kept within ±10%. The traces are scaled by 0.4 so that every level
stays below the measured internet speed (5.7 Mbps). One 180 s run per rule
and trace. Full report: [results/realworld_ll.md](results/realworld_ll.md).

| Rule | Trace | Bitrate kbps real / sim | Stall s real / sim | Latency s real / sim | Same level | Within one level |
|---|---|---|---|---|---|---|
| L2A | Markov | 905 / 593 | 60.6 / 23.6 | 6.5 / 8.6 | 55% | 80% |
| L2A | step drop | 1017 / 979 | 77.7 / 41.8 | 14.8 / 10.4 | 81% | 94% |
| L2A | oscillation | 810 / 557 | 17.9 / 0.0 | 4.6 / 5.1 | 45% | 95% |
| LoL+ | Markov | 471 / 484 | 53.4 / 22.1 | 5.5 / 8.7 | 50% | 100% |
| LoL+ | step drop | 643 / 988 | 79.9 / 53.3 | 15.2 / 12.3 | 38% | 69% |
| LoL+ | oscillation | 319 / 394 | 0.0 / 0.0 | 3.7 / 5.3 | 65% | 100% |

1. **Choices mostly agree within one level** (69–100% of segments).
   Exact agreement is 38–81%; with three levels that is a loose test.
   The gap between the two rules is smaller in the model: real L2A streams
   1.6–2.5 times LoL+'s bitrate, the model's 1.2–1.4 times on Markov and
   oscillation and the same on step drop. The model's L2A is too cautious
   on Markov and oscillation, and its LoL+ too bold on step drop.
2. **The real player stalls about twice as long on the Markov and
   step-drop traces** (53–80 s against 22–53 s), and L2A stalls 18 s on
   oscillation where the model doesn't. With 8 s segments every miss is a
   long stall, and the scaled traces leave little headroom above the
   1.2 Mbps level. These runs also go over the real internet to a public
   server, so they include delays the model doesn't have.
3. **dash.js jumps to the live edge after long stalls.** Its
   `liveCatchup.maxDrift` is unset by default, but in the recordings
   latency climbed to about 22 s during stalls and then fell back near the
   3.5 s target. The model first ran without a jump and drifted to 19–34 s
   of latency. It now jumps when latency passes 20 s, set from these
   recordings, which brings it to 5–12 s against the real 4–15 s.
4. **LoL+ changes the playback rate more in the model** (mean change 0.09
   against 0.04), so the model's catch-up is more active than dash.js's.

Recording limit: dash.js 5.3.0 left the request start and end times empty
in its fragment events, so per-download timing was not recorded; the
download order and level come from the first-byte time and the
representation's bandwidth.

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
| 25 | fugu_lite (trained on the bench matrix, simulator 0.1.0) | ours | 0.784 |
| 27 | rate-based | published | 0.710 |
| 30 | BBA, Pensieve's version | published | 0.639 |
| 31 | bba-pensieve | ours | 0.639 |
| 34 | pensieve (trained on the bench matrix, simulator 0.1.0) | ours | 0.572 |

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
   35 Mbps ladder (fugu_lite 1.55, pensieve 2.65; the models trained on
   simulator 0.1.0, kept in `models/sim010/`).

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
BBA-0, BOLA and RobustMPC each stall 47–77 s on it, while the throughput rule
and the dash.js hybrid don't stall at all.

![Bitrate against bandwidth, and buffer with stalls, per algorithm on train_0003](results/diagnose_train_0003.png)

- **Cause:** the link drops below 100 kbps from t = 171 s to 220 s, while
  the 192 s video is still loading.
- **Throughput rule and dash.js hybrid:** they picked slightly below the
  link rate, so their buffer grew to the 60 s cap and they had downloaded the
  whole video by t = 135 s, before the outage.
- **BBA, BBA-0 and BOLA:** buffer-based logic converts spare buffer into
  higher bitrate, so their buffer stayed at 17–18 s. They were still
  downloading when the outage started, and a 49 s outage is longer than that
  buffer.
- **RobustMPC:** it reached 25 s of buffer but had just requested a 4.3 Mbps
  segment, which took 89 s to arrive.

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
| Same papers: rate-based ranks below buffer-based | Throughput ranks 6.4 vs 3.3 (BBA) in VOD | Yes |
| BBA paper (SIGCOMM 2014): buffer-based cuts rebuffering compared with capacity-based selection at similar bitrate | BBA has *more* stall time than throughput on 4G (2.8 s vs 0.5 s), at higher bitrate (2814 vs 2127 kbps) | **No.** Likely cause: the paper used a much larger buffer and long sessions; here a 60 s cap and a 192 s video favour filling the buffer early (see the diagnosis above) |
| BOLA paper (INFOCOM 2016): BOLA matches or beats throughput-based rules | BOLA ranks 3.9 vs 6.4 for throughput in VOD | Yes |
| Puffer / Fugu (NSDI 2020): in real deployment, simple buffer-based logic was competitive with MPC and learned methods | BBA-0 ranks 2.1 vs 1.9 for RobustMPC in VOD | Consistent (this bench has no real deployment) |
| Pensieve paper: the learned policy beats RobustMPC on the trace sets it was trained for | On seen network types, Pensieve beats RobustMPC in live (2.7 vs 3.2) and low-latency live (1.7 vs 7.1) but not in VOD (3.6 vs 2.9) | Partly |
| Puffer study: learned methods trained in simulation lose their edge on unfamiliar networks | Both learned algorithms fall behind RobustMPC on unseen network types and CDN or protocol conditions; the simulator-trained predictor is off by 125% on real Puffer downloads | Yes |
| Pensieve-PPO / Comyco: on the Pensieve benchmark, PPO and imitation learning beat the original Pensieve | Rerun here: Pensieve-PPO 0.982, and 0.975–0.986 retrained from scratch with its recipe; original Pensieve log 0.925 | Yes (reproduced) |
| Fugu: TCP statistics make download-time prediction more accurate | Fugu's predictor, retrained on real Puffer data: 89.6% vs 80.2% bin accuracy for the harmonic mean | Yes (reproduced) |
| dash.js low-latency work: chunked transfer breaks throughput estimates based on whole segments | Algorithms timing whole segments fall to the lowest quality in low-latency live; the chunk-aware dash.js hybrid does not | Yes |


# Limits

- **Chunk-level models, calibrated on a narrow base:** the matrix models
  loss, reordering, congestion control, handover and HTTP/3 as formulas.
  Since 0.3.0 those formulas are fitted to 567 packet-level sessions
  (Linux TCP Cubic and BBR, aioquic), one seed per case, and checked on
  held-out sessions, including 424 measured afterwards (a second seed,
  handover, CDN misses, GEO with loss). They inherit the testbed's limits: netem's harsh
  reordering, a token bucket that beats the trace when the rate changes
  often, and aioquic as the only QUIC stack, so the HTTP/3 results describe
  aioquic. GEO satellite with loss is now measured, and the model is too
  pessimistic there with Cubic (27 s of stalls against 17 s real); the
  Wi-Fi → LTE handover stall is underestimated (0.1 s against 2.4 s).
- **Real players, small sample:** one or two runs per trace and three
  traces per player; Chrome's throttling leaked on some runs (see
  *Validation: real players*).
- **HTTP/2 only matters for LL-HLS parts here:** with one request at a
  time it behaves like HTTP/1.1 keep-alive, so it is modelled only as the
  way to pipeline part requests in low-latency live.
- **One video and one ladder per mode,** with synthetic segment sizes.
- **Player rules are partial:** hls.js, Shaka and ExoPlayer are their core
  bitrate rules plus, for hls.js and Shaka, cancelling slow downloads.
  Cancelling is not modelled during chunked low-latency transfers, and the
  packet-level player cannot cancel at all (it runs dash.js as `@2`).
  dash.js's low-latency rules (L2A, LoL+) and PIA are checked against their
  source or paper only, not against a real player or real TCP.
- **Scenario and QoE parameters are chosen, not measured:** CDN delays, hit
  rates, satellite RTTs, handover outages and the low-latency penalty weights
  (1.0 per second of latency error, 5.0 per unit of rate change) are set from
  experience and listed for checking in Section 11 of project.md. Standard
  live has no latency term in its QoE.
- **3 seeds per matrix case:** enough for mean ranks across many cases, not
  for strong claims about one case.
- **Learned algorithms:** the published models are one training run each
  (seed 0), with no hyperparameter search, trained and tested on simulator
  0.3.0. Fugu-lite's floor fraction (0.9) was chosen on validation runs that
  include the unseen network types, so version 4's unseen-network results
  are not a clean test of generalisation. Five seeds show the findings are stable, but Fugu-lite's mean QoE
  on unseen networks and its low-latency results vary a lot between runs
  (see *Training seeds*). The testbed sessions and the Pensieve and Sabre
  benchmark rows use the earlier models, trained on 0.1.0. Both are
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
.venv/bin/python -m abrbench.matrix                   # Parts 2 and 3, about 7 min on 4 cores
.venv/bin/python -m abrbench.matrix --transport legacy --out /tmp/m020.csv --no-report  # the same on the 0.2.0 transport model
.venv/bin/python -m abrbench.packet.calibrate fit     # refit the transport model from results/packet*.jsonl
.venv/bin/python -m abrbench.packet.calibrate report  # held-out check: results/calibration.md
.venv/bin/python -m abrbench.learned.seed_study       # Training seeds, about 1.5 min
.venv/bin/python -m abrbench.learned.variant_study    # Learned variants, about 10 min
.venv/bin/python -m abrbench.learned.floor_validation # Fugu-lite's floor on validation seeds
.venv/bin/python -m abrbench.learned.predictor_study  # predictor accuracy; PyTorch and data/puffer
.venv/bin/python -m abrbench.packet.run               # Validation: real TCP/QUIC; Docker, about 40 min
.venv/bin/python -m abrbench.packet.run --suite extra --runner lima      # held-out sessions; Lima VM
.venv/bin/python -m abrbench.packet.run --suite cdn --runner lima
.venv/bin/python -m abrbench.packet.run --suite bbr-extra --runner lima
.venv/bin/python -m abrbench.packet.heldout           # simulator vs the held-out sessions
.venv/bin/python -m abrbench.packet.bbr && .venv/bin/python -m abrbench.packet.bbr_queue
.venv/bin/python -m abrbench.realworld                # Validation: real dash.js; Playwright + Chrome
.venv/bin/python -m abrbench.realworld --only-report  # re-simulate dash.js from the saved manifest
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
