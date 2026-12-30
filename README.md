<img src="assets/icon.svg" width="80" alt="ABR test bench icon">

# ABR test bench

Offline test bench for client-side adaptive bitrate (ABR) selection: eleven
algorithms, including reimplementations of the dash.js, hls.js, Shaka and
ExoPlayer rules and two learned algorithms, compared on the same scenarios
with confidence intervals.
Covers VOD, live and low-latency live, with network, CDN, protocol and
user-behaviour scenarios.

Website: [https://aray4702.github.io/adaptabr-bench](https://aray4702.github.io/adaptabr-bench/): results, algorithms and how to reproduce, built from these docs.

## Comparison results

**How to read these results.** The simulator gives breadth; a finding
counts once real sessions confirm it (real TCP and QUIC on the testbed, real
players in Chrome). Each finding below is tagged: **[real]** confirmed on
real sessions, **[partly]** confirmed in part, **[sim]** simulator only, not
yet a result. The full table, with the real numbers:
[Evidence](RESULTS.md#evidence-what-real-sessions-confirm).

### Test matrix: 14 algorithms, 3 playback modes

40,320 sessions across the five test dimensions, on simulator 0.3.1, whose
transport model is fitted to real TCP and QUIC sessions. Each cell is an
algorithm's mean rank within the same scenario instance (1 = best of 14, by
QoE). These ranks are simulator results (breadth); the tags on the findings
below say which ones real sessions confirm.

![Mean rank per algorithm by mode, network category and behaviour](results/matrix_ranks.png)

Network types the learned algorithms were trained on ("seen") are split
from those they never saw ("unseen"):

| Algorithm | VOD seen | VOD unseen | Live seen | Live unseen | Low-latency seen | Low-latency unseen |
|---|---|---|---|---|---|---|
| throughput | 10.5 | 9.7 | 8.8 | 8.0 | 8.6 | 8.3 |
| bba-pensieve | 5.3 | 5.3 | 8.8 | 8.6 | 11.4 | 10.7 |
| robust_mpc | 3.0 | **2.5** | 3.9 | **3.1** | 9.8 | 9.4 |
| bba0 | 3.2 | 3.8 | 5.5 | 5.9 | 11.4 | 10.7 |
| bola | 5.9 | 6.1 | 9.8 | 9.6 | 11.4 | 10.7 |
| dashjs-dynamic | 9.4 | 10.3 | 7.7 | 8.1 | 3.5 | 4.3 |
| hlsjs | 11.2 | 10.2 | 10.6 | 9.3 | 7.1 | 6.7 |
| shaka | 11.9 | 11.8 | 10.1 | 9.7 | 7.6 | 7.3 |
| exoplayer | 10.4 | 10.3 | 10.7 | 10.7 | 12.5 | 11.3 |
| pia (control theory) | 9.3 | 8.4 | 7.7 | 6.7 | 7.6 | 6.4 |
| dashjs-l2a | 9.5 | 9.6 | 7.0 | 7.1 | **2.4** | 4.5 |
| dashjs-lolp | 8.9 | 7.9 | 8.6 | 8.4 | 4.1 | 5.1 |
| fugu_lite (learned) | **2.5** | 3.4 | **2.6** | 4.1 | 5.1 | 5.6 |
| pensieve (learned) | 3.9 | 5.5 | 3.0 | 5.8 | 2.6 | **3.8** |

- **[partly] Learned algorithms win where they were trained, not elsewhere.**
  On real TCP the published Fugu-lite @4 and Pensieve only tie RobustMPC on
  the network types they trained on, and lose on the others; the floor in
  Fugu-lite @4 does stop its collapse there (−0.10 against RobustMPC, −1.47
  without it). In simulation the
  Fugu-style hybrid leads VOD and live on seen network types; on unseen
  ones RobustMPC leads VOD and live and Pensieve leads low-latency live.
  The hybrid fails where its predictor meets inputs it never trained on: on
  a GEO satellite link with 1% loss it expected 3 s downloads right after
  57 s ones and stalled about 9 minutes per VOD session (simulator 0.3.0).
  Version 4 floors each prediction at 0.9 of the time recent throughput
  implies (a fraction chosen on validation runs), which removes that and
  fixes plain GEO too (58 s of stalls → 0.3 s). Slow CDN origins, node
  failures and no connection reuse still cost it 1.2–4 times what they
  cost RobustMPC. Seven of the eight learned-algorithm findings hold for
  all 5 training seeds. Tuning Pensieve's exploration narrows the unseen-network gap.
- **Among the hand-designed rules, the winner depends on the mode.**
  **[real]** RobustMPC leads VOD: on real TCP every other hand-designed rule
  is worse, except BBA-0 (no clear difference), and the hls.js, Shaka and
  ExoPlayer models are near the bottom. **[partly]** In plain live nothing
  beats it on real TCP, but BBA-0, the dash.js hybrid and PIA are level.
  **[sim, not confirmed]** In low-latency live, the simulator has the dash.js
  rules that time chunks (L2A, LoL+, the hybrid) leading. On real TCP it
  depends on the network: they win on steady paths and stall 18–70 s per
  session on variable-bandwidth paths and GEO with loss; overall
  none beats RobustMPC. The simulator misses those stalls: over HTTPS a
  player sees a chunk's start only after its first 16 KB TLS record, so
  small chunks look fast and these rules pick too high. That can't be
  modelled for all three rules at once, so for them the testbed numbers
  count ([why](RESULTS.md#why-the-simulator-misses-first-byte-timing-stalls)). The PIA buffer controller holds a high bitrate but
  reacts late to drops and ranks in the middle.
- **[sim] LL-HLS partial segments** cost a round trip per part over HTTP/1.1
  (−0.92 QoE against chunked transfer); HTTP/2 removes that everywhere
  except on GEO satellite.
- **[real] Seeks and joins:** buffer-based logic and RobustMPC restart in about 1 s
  (1.0–1.3 s on real TCP); throughput-driven rules reuse old estimates and take
  2.7–3.9 s (2.9–3.6 s real).
- **[partly] Cancelling slow downloads** (as real dash.js, hls.js and Shaka do)
  helps after a lasting drop, but false alarms on short interruptions and
  lost bitrate leave the players' QoE and ranks slightly lower.
- **[real] CDN:** a slow origin costs most (−0.53 QoE on real TCP), more
  than an overloaded edge or a low hit rate. **[real] Protocol:** losing
  keep-alive hurts, most on satellite links; BBR on the server helps
  (+0.63 on real TCP; +0.30 across the simulated VOD matrix).
  **[sim, not confirmed]** In simulation HTTP/3 costs 0.23, almost all
  from reordering; on real sessions the overall change is unclear
  (−0.12 ± 0.24) and HTTP/3 does better on long-RTT paths. Either way this
  is aioquic, not HTTP/3 in general.
- **[sim]** A [per-trace diagnosis](RESULTS.md#per-trace-diagnosis-train_0003) shows the
  biggest 4G stall comes from buffer-based algorithms keeping only 17–18 s of
  buffer before a 49 s outage.

### Machine-learning algorithms: what was done and what came out

Two learned algorithms run in the same matrix as the hand-designed ones
([how they work and are trained](ALGORITHMS.md#3-learned-algorithms)):

- **Fugu-lite** (hybrid, after Puffer's Fugu): a small neural network
  predicts, for each quality, a probability distribution of the next
  download's time from the last 8 downloads; a 5-segment planner then picks
  the quality with the best expected QoE. Trained by supervised learning on
  downloads from 3,744 simulated sessions.
- **Pensieve** (pure learned): a policy network maps buffer, recent
  throughputs and download times, and next segment sizes straight to a
  quality. Trained by reinforcement learning (PPO) with QoE as the reward.

Both are trained on four network types (dynamic bandwidth, congestion,
outages, RTT) and tested on all 24, with 5 training seeds each.

- **They win where they were trained and lose elsewhere.** On seen network
  types Fugu-lite leads VOD and live; on unseen ones RobustMPC leads VOD and
  live. In low-latency live Pensieve is close to the best rules built for
  it. Seven of the eight findings hold for every seed; with version 4 of
  Fugu-lite a slow origin costs it about 2.3 times what it costs
  RobustMPC, not 3.
- **Out-of-range inputs are the failure.** On a satellite link with loss,
  Fugu-lite's predictor expected 3 s downloads right after 57 s ones and
  stalled 9 minutes per session. A floor from recent throughput cut that
  to 21 s (versions 2 and 3, half the time recent throughput implies) and
  to 19 s with plain GEO fixed too (version 4, 0.9 of it, chosen on
  validation runs that include unseen network types, so its unseen results
  are not a clean generalisation test). These are on simulator 0.3.0; on
  0.3.1, which fixed Cubic's rate on that link, version 4 stalls 0.7 s
  there.
- **Variants:** tuning Pensieve's exploration gives the best learned variant;
  the tighter floor gives the best Fugu-lite, ahead of handing decisions to
  RobustMPC when the predictor is doing badly; convolution layers, per-step
  predictors and a tuned predictor don't help.
- **Simulation vs reality:** a predictor trained only in simulation is off by
  160% on real Puffer downloads (harmonic mean 20%); one trained on real data
  is accurate there (18%) but fails in simulation; mixing both is accurate
  on real data but less accurate in simulation than the simulator-only
  one.
  The full Fugu, trained on real TCP, ties RobustMPC on familiar networks and
  stalls 57 s per session on unfamiliar ones.
- **Reproduction:** retrained from scratch with Pensieve-PPO's recipe,
  Pensieve scores 0.975–0.986 on its benchmark (published state of the art
  0.986).

### Checked against reality and the state of the art

- **Evidence round** ([356 sessions](RESULTS.md#evidence-what-real-sessions-confirm)):
  plain live, the published learned models, seeks and swipes, the hls.js,
  Shaka and ExoPlayer models and a testbed without its artefacts, so that
  findings which were simulator only could count. All findings and their
  evidence, from 1,226 real sessions: [results/confirmed.md](results/confirmed.md).
- **Real TCP and QUIC** ([108 packet-level sessions](RESULTS.md#validation-real-tcp-and-quic)):
  clean links match; the original simulator was too optimistic about
  reordering and satellite links and got HTTP/3 wrong in both directions.
  The check also found a simulator bug (fixed in 0.2.0).
- **Calibrated transport model** ([simulator 0.3.0](RESULTS.md#calibrated-transport-model-030)):
  fitted to 26,222 real downloads from 567 sessions, it cuts the error on
  held-out sessions from 0.33 to 0.14 QoE and from 289 to 75 kbps, close to
  the difference between two real runs of the same case (0.12, 60 kbps).
  Rankings move by at most 0.6.
- **Held-out real TCP** ([424 sessions run after calibration](RESULTS.md#held-out-check-real-tcp-after-calibration)):
  a second seed, LTE ↔ Wi-Fi handover, CDN misses and GEO satellite with
  loss. On ordinary conditions the simulator's error stays at 0.13 QoE
  (0.31 before calibration). The check found two errors, both fixed in
  [simulator 0.3.1](RESULTS.md#simulator-031-long-lossy-paths-and-handovers):
  Cubic's loss cap fell too fast with RTT (GEO + loss downloads off by 170%,
  now 40%), and a handover bug in both the testbed and the simulator
  (Wi-Fi → LTE now stalls 5.1 s real, 4.7 s simulated).
- **Real BBR** ([192 Cubic/BBR pairs in a Linux VM](RESULTS.md#bbr-on-real-tcp)):
  on held-out pairs BBR on the video server adds +0.43 QoE, as the
  calibrated simulator predicts (+0.41), and every algorithm gains,
  buffer-based ones included; on GEO with loss it adds +3.0. It loses 0.35
  with a deep router queue shared with a Cubic flow: BBR caps its data in
  flight from the empty-queue RTT, so the full queue limits it to 0.43 of
  the link.
- **Real players** ([dash.js, Shaka, hls.js in Chrome](RESULTS.md#validation-real-players)):
  73–100% of segments are within one quality step of our models. Once the
  models cancel slow downloads as the players do, they stall 0–1.6 s on
  the traces where the real players never stall (2.6–12 s before).
  Matching each player's real buffer rule mattered as much as its bitrate
  rule. In low-latency live, real dash.js L2A and LoL+ choose within one
  level of our models on 69–100% of segments
  ([dash.js L2A and LoL+](RESULTS.md#dashjs-l2a-and-lol-in-low-latency-live)),
  but stall about twice as long.
- **PIA, L2A and LoL+ on real TCP** ([162 sessions](RESULTS.md#pia-l2a-and-lol-on-real-tcp)):
  in VOD the simulator is as accurate for them as for the other rules
  (0.15 QoE). In low-latency live, which the testbed now serves chunk by
  chunk, the order of the rules holds but the simulator is more optimistic
  for the chunk-timing rules (QoE error 0.42); L2A only ties the dash.js
  hybrid for best. [Most of that gap](RESULTS.md#the-low-latency-gap-timing-not-the-rules)
  is timing: chunks arrive a round trip after they exist (the simulator had
  none of that delay), and the testbed client counted the delay as transfer
  time. With both, the simulator reproduces the real bitrates within
  101 kbps and LoL+'s switching (11 against 9 per session).
- **Published benchmarks** ([reproduction](RESULTS.md#reproducing-published-results)):
  Pensieve's BBA reproduces exactly; RobustMPC is within 0.014 QoE, and a
  port of Pensieve's own MPC script makes 94.8% of the published decisions;
  the state-of-the-art Pensieve-PPO reproduces both with its model (0.982 vs
  0.986) and retrained from scratch with its recipe (0.975–0.986 over three
  seeds); our Pensieve trained on the same traces beats the original (0.941
  vs 0.925);
  BOLA and dash.js DYNAMIC match the BOLA authors' simulator within 8%; and
  Fugu's TCP-statistics predictor beats a harmonic mean on real Puffer data.
- **The full Fugu, on real TCP, does not beat RobustMPC:** trained in situ
  on 195 testbed sessions, its predictor beats a harmonic mean on the
  networks it was trained on, where it ties RobustMPC (−0.18 QoE, not
  significant). On loss, reordering and satellite networks it never saw, it
  stalls 57 s per session (−5.1 QoE).
- **Real data hurts simulator-trained models:** the bench's learned
  predictor is off by 160% on real Puffer downloads, against 20% for a
  harmonic mean.

Details, the published-trends check and the model's limits:
[RESULTS.md](RESULTS.md#part-2-test-matrix) and
[learned algorithms](RESULTS.md#part-3-learned-algorithms).
How each algorithm works and how the learned ones are trained:
[ALGORITHMS.md](ALGORITHMS.md). All tables:
[results/matrix_summary.md](results/matrix_summary.md).

### VOD baseline: 6 algorithms, 4 bandwidth scenarios

780 sessions. Bars are means, whiskers are 95% bootstrap confidence intervals.

![QoE, bitrate, stall time and switches for six ABR algorithms across four bandwidth scenarios](results/mvp_chart.png)

Mean QoE per segment, default linear weights (higher is better). **Bold** is the best in each scenario;
"≈" marks a difference from the best that is not significant at 95%.

| Scenario | throughput | bba-pensieve | bba0 | bola | robust_mpc | dashjs-dynamic |
|---|---|---|---|---|---|---|
| step_drop | 2.061 | 2.395 | 2.387 ≈ | **2.490** | 2.228 | 1.862 |
| oscillation | 1.591 | 1.305 | 1.652 | 1.312 | **1.738** | 1.682 ≈ |
| markov | 1.246 | 1.412 | 1.214 | 1.490 | **1.575** | 1.325 |
| belgium_4g | 1.809 ≈ | 1.912 | 2.076 | 1.944 | **2.197** | 1.909 ≈ |

- **No single winner.** RobustMPC is best on three of four scenarios under
  these weights; the buffer-based algorithms win on a sudden bandwidth drop.
- **The top group mostly survives other QoE weights; the order below it
  doesn't.** Under the Pensieve paper's log and HD weightings, the winner
  above is still best or tied in 11 of 12 cases, but lower ranks reshuffle
  (Kendall τ 0.33–1.00).
- **BOLA is close to simple BBA** (0.01–0.10 QoE above it), including heavy
  switching on oscillating bandwidth (34 switches per session).
- **The dash.js hybrid switches least** (6–7 per session, against 9–34) and,
  with its rules that cancel slow downloads, hardly stalls, at the cost of
  340–820 kbps of bitrate.
- **BBA-0's hysteresis** cuts switching by 25–44% but adds stalls with a short
  buffer.

These are first results from a simplified simulator, not claims about real
players. Setup, all metrics, findings and limits: [RESULTS.md](RESULTS.md).
Per-scenario intervals and every paired comparison:
[results/mvp_summary.md](results/mvp_summary.md). Goals and plan:
[project.md](project.md).

## Running it

Requires Python 3.10+. The simulator uses only the standard library; the
chart needs Matplotlib.

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/fetch_belgium_4g.py         # real 4G traces (~384 KB); optional
.venv/bin/python -m unittest discover -s tests -t .   # tests
.venv/bin/python -m abrbench.run_mvp                  # -> results/mvp.csv, mvp_summary.md, mvp_chart.png
.venv/bin/python -m abrbench.report results/mvp.csv   # rebuild summary and chart from a CSV
.venv/bin/python -m abrbench.matrix                   # full test matrix, ~7 min on 4 cores -> results/matrix_*
.venv/bin/python -m abrbench.matrix --transport legacy --out /tmp/m.csv   # same, on the 0.2.0 transport model
.venv/bin/python -m abrbench.matrix --modes vod --parts core --seeds 1   # a quick subset
.venv/bin/python -m abrbench.diagnose --ghent train_0003  # per-trace timeline -> results/diagnose_*
.venv/bin/python -m abrbench.site                    # rebuild the website in docs/ from the Markdown
```

Retraining the learned algorithms needs PyTorch (about 700 MB installed); the
trained models in `models/` run without it:

```sh
.venv/bin/pip install --no-cache-dir -r requirements-train.txt
.venv/bin/python -m abrbench.learned.train_fugu       # ~1 min on 8 cores
.venv/bin/python -m abrbench.learned.train_pensieve   # ~4 min on 8 cores (an asleep Mac pauses it)
.venv/bin/python -m abrbench.learned.predictor_study  # predictor variants; needs data/puffer
.venv/bin/python -m abrbench.learned.variant_study    # every variant on the full matrix (no PyTorch)
.venv/bin/python -m abrbench.learned.floor_validation # Fugu-lite floor fraction on validation seeds (no PyTorch)
```

Validation and reproduction (each needs extra software or data; see
[ALGORITHMS.md](ALGORITHMS.md#6-reference-implementations)):

```sh
.venv/bin/python -m abrbench.packet.run && .venv/bin/python -m abrbench.packet.compare  # real TCP/QUIC; Docker
.venv/bin/python -m abrbench.packet.calibrate fit    # refit the transport model from results/packet*.jsonl
.venv/bin/python -m abrbench.packet.calibrate report # held-out check -> results/calibration.md
limactl create --name=abrbench-bbr abrbench/packet/lima-bbr.yaml --set '.mounts[0].location="'"$PWD"'"'
limactl start abrbench-bbr                                       # Ubuntu VM whose kernel has BBR
.venv/bin/python -m abrbench.packet.run --suite bbr --runner lima   # Cubic vs BBR; writes results/packet_bbr.md
.venv/bin/python -m abrbench.packet.run --suite extra --runner lima       # second seed, handover, GEO + loss
.venv/bin/python -m abrbench.packet.run --suite cdn --runner lima         # CDN misses and slow origins on real TCP
.venv/bin/python -m abrbench.packet.run --suite bbr-extra --runner lima   # BBR, second seed and GEO + loss
.venv/bin/python -m abrbench.packet.heldout          # simulator vs those held-out sessions
.venv/bin/python -m abrbench.packet.run --suite control --runner lima     # PIA, L2A, LoL+; VOD and low-latency live
.venv/bin/python -m abrbench.packet.control_report   # -> results/packet_control.md
.venv/bin/python -m abrbench.packet.run --suite evidence --runner lima  # the evidence round (Lima VM)
.venv/bin/python -m abrbench.packet.confirmed       # what real sessions confirm -> results/confirmed.md
.venv/bin/python -m abrbench.packet.ll_gap           # why low-latency live differs -> results/ll_gap.md
.venv/bin/python -m abrbench.packet.fb_gap           # why first-byte-timing stalls differ -> results/first_byte_gap.md
.venv/bin/python -m abrbench.packet.bbr_queue        # why BBR loses with a deep shared queue
.venv/bin/pip install playwright                     # real players in your installed Chrome
.venv/bin/python -m abrbench.realworld               # dash.js
.venv/bin/python -m abrbench.realworld_players       # Shaka and hls.js
.venv/bin/python -m abrbench.realworld_ll            # dash.js L2A and LoL+, low-latency live (--rebuild: no Chrome)
.venv/bin/python -m abrbench.learned.puffer fetch 2025-09-27 2025-09-28 2025-09-29   # ~1.2 GB
git clone --depth 1 -b torch https://github.com/godka/Pensieve-PPO data/sota/pensieve-ppo
git clone --depth 1 https://github.com/UMass-LIDS/sabre data/sota/sabre
.venv/bin/python -m abrbench.sota.pensieve_bench     # Pensieve benchmark
.venv/bin/python -m abrbench.sota.pensieve_bench --mpc-study   # RobustMPC vs Pensieve's script
.venv/bin/python -m abrbench.sota.train_pensieve_ppo # Pensieve-PPO's recipe from scratch; PyTorch, ~2 h
.venv/bin/python -m abrbench.sota.sabre_bench        # Sabre
.venv/bin/python -m abrbench.sota.fugu_ttp           # Fugu's predictor; PyTorch + Puffer data
.venv/bin/python -m abrbench.packet.run --suite fugu-collect       # full Fugu, round 1 data; Docker
.venv/bin/python -m abrbench.sota.fugu_insitu --train               # PyTorch
.venv/bin/python -m abrbench.packet.run --suite fugu-collect-self   # round 2: Fugu plays
.venv/bin/python -m abrbench.sota.fugu_insitu --train
.venv/bin/python -m abrbench.packet.run --suite fugu-eval           # Docker
```

Scenarios: three synthetic dynamic-bandwidth families (30 seeded instances
each) and 40 real 4G/LTE logs from Ghent, scaled ×0.1; see
[data/belgium_4g/README.md](data/belgium_4g/README.md) for source, citation and
why they are scaled. The logs are not included in this repository; the fetch
script downloads them and checks their SHA-256. Without them, `run_mvp` skips
the `belgium_4g` scenario.

The summary gives each metric's mean with a 95% bootstrap confidence interval,
and paired QoE differences: algorithms run on the same trace instances and
seeds, so each comparison bootstraps per-pair differences.

## Layout

| Path | What it holds |
|---|---|
| `abrbench/types.py` | The shared interface: `Observation` in, `Decision` out |
| `abrbench/algorithms/` | `ThroughputRule`, `BBA` (Pensieve's simplified BBA, `bba-pensieve`), `BBA0` (paper BBA-0 with hysteresis), `BOLA`, `RobustMPC`, `DashDynamic` (dash.js default throughput/BOLA hybrid with InsufficientBufferRule); `players.py`: `HlsJs`, `Shaka`, `ExoPlayer`; `control.py`: `PIA` (PI controller on the buffer); `lowlatency.py`: `L2A`, `LoLP` (dash.js low-latency rules); `GuardedAlgorithm` (fallback + decision timing) |
| `assets/icon.svg` | Project icon |
| `abrbench/sim/network.py` | Bandwidth trace plus time-varying RTT, queueing delay, loss, reordering and handovers |
| `abrbench/sim/cdn.py` | CDN models: all hits, or parametric hit/miss, shield, slow origin, overload, failure, errors, live-edge misses, chunked or not |
| `abrbench/sim/protocol.py` | Protocol models: handshakes, keep-alive, HTTP/3 0-RTT and connection migration; picks the transport (TCP or QUIC, Cubic or BBR) |
| `abrbench/sim/transport.py` | Transport model per kind: goodput efficiency, loss and reordering response, Cubic's window ceiling, slow start, timeout backoff, share against a competing flow. The calibrated parameter set (default) and the 0.2.0 set (`legacy`) |
| `abrbench/sim/video.py` | Bitrate ladder and per-segment sizes (synthetic VBR) |
| `abrbench/sim/player.py` | Event-driven player for VOD, live and low-latency live: chunked delivery, catch-up, seeks, pauses, swipes, channel switches |
| `abrbench/sim/metrics.py` | VOD metrics, live latency and catch-up metrics, CDN and protocol diagnostics; linear, log and HD QoE |
| `abrbench/scenarios.py` | The test matrix: 24 networks, 12 CDN conditions, 7 protocols, 12 behaviours, and the reduced case list |
| `abrbench/matrix.py`, `matrix_report.py` | Parallel matrix runner; rank and paired-difference summary and charts |
| `abrbench/diagnose.py` | Per-trace timeline and stall explanation |
| `abrbench/splits.py` | Train / validation / test / out-of-distribution split for learned algorithms |
| `abrbench/learned/` | `FuguLite` (learned download-time predictor + expected-QoE MPC), `Pensieve` (PPO policy); NumPy inference; `train_fugu.py`, `train_pensieve.py` (PyTorch) |
| `abrbench/learned/puffer.py`, `predictor_study.py`, `variant_study.py`, `floor_validation.py` | Real Puffer data for the predictor; predictor variants; every learned variant on the matrix; choosing Fugu-lite's floor on validation seeds |
| `abrbench/packet/` | Packet-level layer: real HTTPS/TCP and HTTP/3 through netem in Docker (or, for BBR, in a Lima Ubuntu VM), compared with the simulator; `calibrate.py` fits the transport model to its sessions; `heldout.py` checks it on sessions it wasn't fitted to; `control_report.py` checks PIA, L2A and LoL+ (VOD and chunked low-latency live); `confirmed.py` lists what the real sessions confirm (each algorithm against RobustMPC, each CDN and protocol condition, real against simulated); `ll_gap.py` explains the low-latency gap (chunk delay, chunk timing, and the testbed's Nagle and slow-start-after-idle effects); `bbr_queue.py` explains BBR's deep-queue loss; `fb_gap.py` explains why the simulator misses the stalls of rules that time chunks from their first byte (TLS records, the tbf burst) |
| `abrbench/realworld.py`, `realworld_players.py`, `realworld_ll.py` | Real dash.js, Shaka and hls.js in headless Chrome against throttled bench traces; `realworld_ll.py`: dash.js L2A and LoL+ on a low-latency stream |
| `abrbench/sota/` | Reproduction: Pensieve benchmark (ported simulator, published logs, Pensieve-PPO model and its training recipe, Pensieve's MPC script), Sabre adapter and runner, Fugu's predictor on Puffer data, and the full Fugu (TTP + stochastic MPC) trained in situ on the packet-level testbed |
| `models/` | Trained weights (`fugu_lite.npz`, `pensieve.npz`; `seeds/` for training seeds 0–4; `variants/`; `sim010/` for the models trained on simulator 0.1.0, which played the testbed sessions and the benchmark rows; `sota/` for benchmark-trained models and the converted Pensieve-PPO model, with its BSD licence in `models/sota/README.md`), loaded with NumPy |
| `ALGORITHMS.md` | How every algorithm works; training data, models and settings for the learned ones |
| `abrbench/traces.py` | Synthetic dynamic-bandwidth traces; Ghent 4G and Pensieve-format loaders |
| `abrbench/stats.py` | Bootstrap confidence intervals, paired differences |
| `abrbench/report.py` | Summary tables and the Matplotlib chart |
| `abrbench/site.py`, `docs/` | Static website generator (standard library only) and its output, served by GitHub Pages; rebuild after changing README, RESULTS or ALGORITHMS |

## Adding an algorithm

Subclass `ABRAlgorithm`, set `name` and `version`, implement
`decide(obs: Observation) -> Decision`, and reset per-session state in
`reset()`. Use only fields of `Observation`; they are what a real player can
see. Wrap it in `GuardedAlgorithm(algo, BBA(), budget_s=...)` to get fallback
and latency measurement.

## Reproducibility

Every run is determined by the simulator version (`abrbench.SIM_VERSION`),
the algorithm label (`name@version`), the trace and the seed; all four are
written to each CSV row. Decision latency is measured wall-clock time and is
the only non-deterministic column. The current simulator is 0.3.1;
`--transport legacy` reproduces 0.2.0's matrix exactly.

## License

MIT. See [LICENSE](LICENSE). The Ghent 4G dataset, the Puffer data and the
reference code in `data/sota/` are not covered and not included; they are
downloaded from their authors and keep their terms. The converted
Pensieve-PPO model in `models/sota/` keeps its BSD-2-Clause licence (see
`models/sota/README.md`).
