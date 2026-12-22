# Algorithms and training methods

This page describes every ABR algorithm in the bench, and how the two learned
ones are trained. Results are in [RESULTS.md](RESULTS.md); the plan is in
[project.md](project.md).

Contents:

1. [Common interface](#1-common-interface)
2. [Hand-designed algorithms](#2-hand-designed-algorithms)
3. [Learned algorithms](#3-learned-algorithms)
4. [Training methods](#4-training-methods)
5. [Training split, seeds and reproducibility](#5-training-split-seeds-and-reproducibility)
6. [Reference implementations](#6-reference-implementations)

## 1. Common interface

Every algorithm implements one method, `decide(obs: Observation) -> Decision`
([abrbench/types.py](abrbench/types.py)). It is called once before each
segment request, the moment a real player decides.

**What an algorithm can see (`Observation`):** current time, playback mode,
buffer level, last quality, the index of the next segment and how many remain
(VOD), segment duration, the bitrate ladder, the sizes of the next segments
(VOD; live gets estimates from bitrate × duration), the history of completed
downloads, user events since the last decision, the protocol in use, and in
live the current latency, target latency and playback rate.

Each download record holds the segment index, quality, size, request time,
time to first byte and transfer time, plus, in low-latency live, the time
spent actually receiving bytes. Nothing server-side is visible: an algorithm
can sense a CDN miss only through a longer time to first byte.

**What it returns (`Decision`):** a quality index and, for low-latency live
only, an optional playback rate. None of the current algorithms sets the rate;
the player's catch-up controller does.

**Guard:** in the comparisons every algorithm runs inside `GuardedAlgorithm`
([abrbench/algorithms/base.py](abrbench/algorithms/base.py)). If it raises an
error, returns an invalid quality or takes longer than its time budget, that
decision falls back to `bba-pensieve`. The budget is 50 ms, or 1 s for
RobustMPC and Fugu-lite. The guard also records decision times. No fallback
has happened in any published run.

**Labels:** results name each algorithm `name@version`. The version changes
whenever the logic changes, so results from different logic are never mixed.

## 2. Hand-designed algorithms

All take 4 s segments and the ladder 300 / 750 / 1200 / 1850 / 2850 / 4300
kbps in the published runs (2 s segments in low-latency live). "Throughput"
of a download means size ÷ (time to first byte + transfer time) unless stated
otherwise.

### throughput@1: rate-based

[abrbench/algorithms/throughput.py](abrbench/algorithms/throughput.py)

- **Estimate:** harmonic mean of the last 5 download throughputs.
- **Choice:** the highest bitrate at or below 0.9 × the estimate; lowest if
  there's no history.
- **Source:** the classic rate-based baseline of the MPC and Pensieve papers.

### bba-pensieve@1: buffer-based, Pensieve's version

[abrbench/algorithms/bba.py](abrbench/algorithms/bba.py) (`BBA`)

- **Choice:** lowest quality below a 5 s reservoir, highest above 15 s
  (reservoir + 10 s cushion), and in between the quality *index* rises
  linearly with buffer level. No memory of the last choice.
- **Source:** the simplified BBA used as a baseline in Pensieve's code. It is
  also the guard's fallback.

### bba0@1: BBA-0 as published

[abrbench/algorithms/bba.py](abrbench/algorithms/bba.py) (`BBA0`)

- **Rate map:** below the reservoir, lowest quality; above reservoir +
  cushion, highest. In between, a target rate f(B) rises linearly *in kbps*
  from the lowest to the highest bitrate.
- **Hysteresis:** switch up only when f(B) reaches the next higher bitrate
  (then take the highest bitrate below f(B)); switch down only when it falls
  to the next lower one (then take the lowest bitrate above f(B)); otherwise
  keep the last quality.
- **Parameters:** 5 s reservoir and 10 s cushion, the same as `bba-pensieve`.
  The paper used larger values with a 240 s buffer.
- **Source:** Huang et al., SIGCOMM 2014.

### bola@1: BOLA-BASIC

[abrbench/algorithms/bola.py](abrbench/algorithms/bola.py)

- **Utilities:** u_i = ln(b_i) − ln(b_0) + 1 for each bitrate b_i.
- **Parameters:** target buffer = max(18 s, 10 s + 2 s × number of levels),
  so 22 s here; gp = (u_top − 1) / (target / 10 − 1); Vp = 10 / gp.
- **Choice:** the quality maximising (Vp × (u_i − 1 + gp) − buffer) / b_i.
- **Source:** Spiteri et al., INFOCOM 2016, with parameters checked against
  the dash.js source.
- **Sabre parameters (option):** `BOLA(sabre_params=(25, 5), bola_o=True)`
  uses Sabre's form instead, Vp = (buffer size − segment duration) ÷
  (u_top − 1 + gp) with gp = 5, plus the BOLA-O up-switch check. Only used
  to compare with Sabre (section 6).

### robust_mpc@1: RobustMPC

[abrbench/algorithms/mpc.py](abrbench/algorithms/mpc.py)

- **Prediction:** harmonic mean of the last 5 throughputs, divided by
  (1 + the largest relative prediction error over the last 5 downloads).
- **Plan:** tries every quality sequence for the next 5 segments (6^5 =
  7,776) and simulates the buffer under the predicted throughput. Score =
  sum of bitrates (Mbps) − 4.3 × stall time − 1 × sum of bitrate changes.
  Takes the first quality of the best sequence.
- **Source:** Yin et al., SIGCOMM 2015.

### dashjs-dynamic@2: dash.js default logic

[abrbench/algorithms/dashjs.py](abrbench/algorithms/dashjs.py)

- **Throughput rule:** two exponentially weighted averages of throughput
  (half-lives 3 s and 8 s, zero-bias corrected); the lower one × 0.9. In
  low-latency live, throughput is timed only while bytes arrive, as dash.js
  does for chunked transfer.
- **Switching:** throughput rule until the buffer reaches 12 s, then BOLA;
  back to the throughput rule below 6 s.
- **BOLA here** adds dash.js's startup state (choose by throughput until the
  buffer fills) and the BOLA-O check (don't jump above the throughput
  choice unless the last quality was already higher).
- **InsufficientBufferRule:** caps the quality at average throughput × 0.7
  × buffer ÷ segment duration, from the third segment after a start or seek;
  lowest quality on an empty buffer; off in low-latency live. The final
  choice is the lower of the rule's cap and the chosen quality.
- **Source:** dash.js source (development branch, read 2026-12-21).
- **Not modelled:** placeholder buffer, download delays, SwitchHistoryRule,
  request abandonment, and the low-latency rules L2A and LoL+ (off by
  default in dash.js).

### hlsjs@1: hls.js

[abrbench/algorithms/players.py](abrbench/algorithms/players.py) (`HlsJs`)

- **Estimate:** two EWMAs of throughput excluding time to first byte
  (half-lives 3 s and 9 s), the lower one; 500 kbps before any download.
- **Choice:** the highest level that passes two checks. Bandwidth × 0.95
  (× 0.7 for a switch up) must cover the bitrate, and the fetch must finish
  before the buffer runs out, first with no extra starvation allowed, then
  allowing min(segment duration, 4 s). Live skips the fetch-time check. The
  first segment uses factor 1 and a starvation budget of buffer ÷ 2 + 4 s.
- **Source:** hls.js `AbrController` (master branch, read 2026-12-21).
- **Not modelled:** emergency abandonment of slow downloads, codec and
  resolution filters, LL-HLS partial segments.

### shaka@1: Shaka Player

[abrbench/algorithms/players.py](abrbench/algorithms/players.py) (`Shaka`)

- **Estimate:** two EWMAs (half-lives 2 s and 5 s), the lower one. Downloads
  under 16 kB are ignored; 1 Mbps is used until 128 kB have been measured.
- **Choice:** walking up the ladder, a level fits when its bitrate ÷ 0.95 ≤
  estimate ≤ the next bitrate ÷ 0.85; the highest fitting level wins.
- **Switching:** at most every 8 s, except an immediate choice once the
  first good estimate exists.
- **Source:** Shaka Player `SimpleAbrManager` (main branch, read 2026-12-21).
- **Not modelled:** bandwidth samples taken during a download (real Shaka
  feeds progress events to its estimate) and aborting the request in flight
  when it switches down (`StreamingEngine.shouldAbortCurrentRequest_`). The
  real-player check shows this is how real Shaka avoids the stalls our model
  has after a sudden drop.

### exoplayer@1: ExoPlayer / Media3

[abrbench/algorithms/players.py](abrbench/algorithms/players.py) (`ExoPlayer`)

- **Estimate:** sliding weighted median of throughput, each download weighted
  by √bytes, keeping the last 2,000 units of weight; 1 Mbps until 2 s of
  transfer or 512 KiB have been seen.
- **Choice:** highest bitrate within estimate × 0.7, scaled by the share of
  a segment's duration left after time to first byte.
- **Buffer gates:** switch up only with at least 10 s buffered (live: at most
  75% of the latency headroom); never switch down with 25 s or more buffered.
- **Source:** AndroidX Media3 `AdaptiveTrackSelection` and
  `DefaultBandwidthMeter` (release branch, read 2026-12-21).
- **Not modelled:** replacing already-buffered chunks, initial estimates by
  network type and country.

## 3. Learned algorithms

Both are trained with PyTorch but run with NumPy only. Weights are stored in
[models/](models/) as small `.npz` files (about 90 KB each), so evaluating
them needs no PyTorch.

### fugu_lite@1: learned predictor + MPC (hybrid)

[abrbench/learned/fugu.py](abrbench/learned/fugu.py)

In the style of Fugu from the Puffer project (Yan et al., NSDI 2020, as
recalled). Two parts:

**1. Download-time predictor (learned).** For a segment of a given size, it
outputs a probability for each of 21 download-time bins with edges 0, 0.1,
0.2, 0.3, 0.5, 0.75, 1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12.5, 15, 20, 30, 45, 60 s
and an open last bin. Bin centres stand for each bin (90 s for the last).

Inputs, 39 numbers:

| Inputs | Count |
|---|---|
| Last 8 downloads, newest first, zero-padded: size (MB), total time (s, capped at 90), time to first byte (s, capped at 10), log(1 + active throughput in Mbps) | 32 |
| Number of past downloads ÷ 8, capped at 1 | 1 |
| Playback mode (one-hot: VOD, live, low-latency live) | 3 |
| Segment duration ÷ 4 | 1 |
| Candidate segment size (MB) | 1 |
| log(1 + size ÷ harmonic-mean throughput of the last 5), i.e. a naive download time | 1 |

Inputs are standardised with the training set's mean and standard
deviation. Network: 39 → 128 → 128 → 21, ReLU between layers, softmax on the
output.

**2. Planner (rule).** Over the next 5 segments (fewer near the end of a
VOD), it maximises *expected* QoE under the predicted distributions by
dynamic programming over buffer level:

- Buffer is discretised in 0.25 s steps up to 60 s.
- For each step, quality and download-time bin: stall = max(0, time −
  buffer); next buffer = max(buffer − time, 0) + segment duration, capped.
- Reward = bitrate (Mbps) − 4.3 × expected stall − 1 × |bitrate change|,
  the same weights as RobustMPC.
- The same predicted distribution is used for every lookahead step (the
  history isn't updated with hypothetical downloads).

**Differences from Fugu:** one predictor for all lookahead steps (Fugu
trains one per step); no TCP statistics, which a browser player can't see;
trained on simulated sessions, not real deployment logs.

### pensieve@1: reinforcement-learning policy (pure learned)

[abrbench/learned/pensieve.py](abrbench/learned/pensieve.py)

In the style of Pensieve (Mao et al., SIGCOMM 2017, as recalled). A policy
network maps the player state straight to a quality.

State, 30 numbers:

| State | Count |
|---|---|
| Last quality ÷ 5 | 1 |
| Buffer ÷ 10 s (capped at 60 s) | 1 |
| Last 8 download throughputs (Mbps ÷ 10, capped at 50 Mbps), newest first | 8 |
| Last 8 download times (s ÷ 10, capped at 60 s) | 8 |
| Next segment size at each quality (MB) | 6 |
| Segments remaining ÷ 48 (1 in live) | 1 |
| Playback mode (one-hot) | 3 |
| Live latency − target latency, ÷ 10, clipped to ±3 (0 in VOD) | 1 |
| Number of past downloads ÷ 8 | 1 |

Network: 30 → 128 → 128 → 6, ReLU between layers. At test time it picks
the most likely quality (no sampling).

**Differences from Pensieve:** dense layers instead of 1-D convolutions over
the histories; PPO instead of A3C; the state adds mode and latency so one
policy covers all three modes; the reward counts startup and seek waiting.

### Learned variants

Each variant is a separate model in `models/variants/`, compared in
`abrbench.learned.variant_study` (results: RESULTS.md, *Learned variants*).

| Variant | What changes |
|---|---|
| `fugu_lite_tuned` | Predictor width 64 and learning rate 0.003, the best cross-entropy on simulator validation in a 3 × 3 grid (widths 64, 128, 256; learning rates 0.0003, 0.001, 0.003) |
| `fugu_lite_perstep` | The lookahead step (1–5, one-hot) is an extra input, and training also uses the downloads 1–4 steps after each decision, so one network plays the role of Fugu's five per-step predictors |
| `fugu_lite_puffer` | Predictor trained on real Puffer downloads only (see *Real network data* below) |
| `fugu_lite_mixed` | Predictor trained on simulator data plus the same number of Puffer examples |
| `fugu_lite_hedged` | Published model, plus a fallback: after each download it compares the predictor's expected time and the harmonic-mean estimate with the real time (absolute log error). Once 3 downloads are scored, if the predictor's mean error over the last 5 is larger, RobustMPC (kept running alongside) decides instead |
| `pensieve_tuned` | Learning rate 0.001 and entropy bonus 0.1 → 0.01, the best of the grid below |
| `pensieve_conv` | Pensieve's original actor shape: 1-D convolutions (kernel 4, 128 filters, ReLU) over the throughput, download-time and next-size vectors, a dense layer over the other inputs, then 128 hidden units |

## 4. Training methods

### Fugu-lite predictor: supervised learning

[abrbench/learned/train_fugu.py](abrbench/learned/train_fugu.py)

- **Data:** sessions on the training split (section 5): 13 network
  scenarios × 12 user behaviours × 6 instances = 936 cases. Each case is
  played by four ABR policies: RobustMPC, `bba-pensieve`, the throughput
  rule, and BBA-0 with a random quality 30% of the time. Mixing policies
  shows the predictor a wide range of segment sizes and buffer states.
  3,744 sessions in all.
- **Examples:** every finished download is one example: the inputs above at
  the moment of the request, with the size actually requested, and the
  download time it took (time to first byte + transfer) as the target bin.
  Aborted downloads are dropped. About 227,000 training examples.
- **Validation:** one instance per case on validation seeds (about 37,000
  examples); also one instance per case on the unseen network types (about
  30,000), used only for reporting.
- **Loss and optimiser:** cross-entropy over the 21 bins; Adam, learning
  rate 0.001, batches of 512, up to 30 epochs.
- **Stopping:** after 4 epochs without a validation improvement; the best
  epoch is kept.
- **Cost:** about 1 minute on 8 cores, most of it generating data. The data
  lives in memory only.

### Pensieve policy: reinforcement learning (PPO)

[abrbench/learned/train_pensieve.py](abrbench/learned/train_pensieve.py)

- **Episodes:** each is one simulated session on a random training network,
  with a random user behaviour (any mode) and a random training seed. The
  policy samples each quality from its output probabilities.
- **Reward per segment,** in the bench's linear QoE units: bitrate (Mbps) −
  4.3 × stall time − 1 × |bitrate change from the previous segment of the
  same video|. The wait after a start or seek counts as stall. A segment
  aborted by a seek or swipe gives only its stall penalty. Rewards are
  multiplied by 0.1 for training.
- **PPO settings:**

  | Setting | Value |
  |---|---|
  | Iterations × sessions per iteration | 3,000 × 64 (192,000 sessions) |
  | Discount γ, GAE λ | 0.99, 0.95 |
  | Clip range | 0.2 |
  | Updates per iteration | 4 passes, minibatches of 1,024 decisions |
  | Optimiser | Adam, learning rate 0.0003, gradient norm clipped at 0.5 |
  | Value loss weight | 0.5 |
  | Entropy bonus | 0.03 falling linearly to 0.003 |
  | Value network | Same shape as the policy, 30 → 128 → 128 → 1 |

- **Checkpoint choice:** every 25 iterations the greedy policy plays 156
  validation sessions (each training network × behaviour, on validation
  seeds). The checkpoint with the best mean QoE is kept. That mean mixes
  modes, so it is only used to compare checkpoints.
- **Cost:** about 3 minutes on 8 cores.
- **Tuning grid:** learning rate (0.0001, 0.0003, 0.001) × entropy schedule
  (0.03 → 0.003 or 0.1 → 0.01), five runs, seed 0, scored by the best
  validation checkpoint. The convolutional actor was trained with the
  published setting.

### Real network data (Puffer)

[abrbench/learned/puffer.py](abrbench/learned/puffer.py)

- **Source:** the Puffer project's public per-chunk logs
  (puffer.stanford.edu/data-description; Yan et al., NSDI 2020): for each
  chunk sent to a real viewer, send time, size and TCP state, and when the
  viewer acknowledged it. Download time = acknowledgement − send time.
- **Days:** 2025-09-27 and 2025-09-28 for training (600,000 examples),
  2025-09-29 for testing (300,000). Sessions are sampled by hash.
- **Same inputs as Fugu-lite:** Puffer pushes chunks without a request, so
  time to first byte is approximated by the TCP RTT at send time; mode is
  live; chunks are 2.002 s.
- **Not redistributed:** `data/puffer/` is git-ignored; fetch it with
  `python -m abrbench.learned.puffer fetch <days>`.

### Training on the Pensieve benchmark

`train_pensieve --bench pensieve` trains on the Pensieve benchmark instead of
the bench's own networks (section 6): the 127 training traces of
Pensieve-PPO, every fifth held out for validation. Each episode is a random
training trace starting at a random point, played in the ported Pensieve
simulator; the reward is Pensieve's per-chunk QoE. Results:
`models/sota/pensieve_ours_bench.npz` (published setting) and
`pensieve_ours_bench_tuned.npz` (tuned setting).

## 5. Training split, seeds and reproducibility

[abrbench/splits.py](abrbench/splits.py)

| Set | Network types | Seeds | 4G logs |
|---|---|---|---|
| Training | dynamic bandwidth, congestion, outage, RTT | 1000 and up | 30 |
| Validation | same | 500–999 | 4 |
| Test (the matrix) | all 24 networks, with every CDN and protocol setting | 0–2 | 6 (3 used) |

- **Unseen in training:** loss, reordering, long RTT, handover and combined
  networks; every CDN condition other than all hits; every protocol other
  than HTTP/1.1 keep-alive.
- **4G logs** are split by log, not by seed: the matrix maps seed s to log
  (7s + 3) mod 40, so the logs used by seeds 0–5 are test logs.
- **Training seeds:** the published models (`models/fugu_lite.npz`,
  `models/pensieve.npz`) use training seed 0. To measure how much results
  depend on the seed, each learned algorithm is also trained with seeds 0–4
  (`models/seeds/`) and evaluated with `abrbench.learned.seed_study`; see
  the *Training seeds* section of [RESULTS.md](RESULTS.md). For Fugu-lite the
  seed changes the initial weights and batch order (the data is the same);
  for Pensieve it also changes which sessions are played and the sampled
  actions.
- **Retraining:**

  ```sh
  .venv/bin/pip install --no-cache-dir -r requirements-train.txt   # PyTorch, ~700 MB installed
  .venv/bin/python -m abrbench.learned.train_fugu                    # seed 0 -> models/fugu_lite.npz
  .venv/bin/python -m abrbench.learned.train_pensieve                # seed 0 -> models/pensieve.npz
  .venv/bin/python -m abrbench.learned.train_fugu --seeds 0 1 2 3 4  # -> models/seeds/
  .venv/bin/python -m abrbench.learned.train_pensieve --seed 3 --out models/seeds/pensieve_s3.npz
  .venv/bin/python -m abrbench.learned.seed_study                    # needs results/matrix.csv
  ```

  Training is seeded. On the machine used here (PyTorch 2.16.0, Apple
  Silicon, 8 workers), retraining seed 0 reproduced the published models bit
  for bit; other PyTorch versions, machines or thread counts may give
  slightly different weights.
- **Seed study:** `abrbench.learned.seed_study` runs every seed's models on
  each test-matrix instance (3 seeds × 916 cases) and ranks them per
  instance against the nine hand-designed algorithms taken from
  `results/matrix.csv`, i.e. 11 algorithms per ranking, as in the main
  matrix. It reports mean ± standard deviation across seeds and checks each
  phase 3 finding seed by seed.

## 6. Reference implementations

Each algorithm is checked against its authors' code where it is public.
The code is fetched into `data/sota/` (git-ignored) and was read before it
was run. Results: RESULTS.md, *Reproducing published results*.

| Source | Licence and version | What is used |
|---|---|---|
| [Pensieve-PPO](https://github.com/godka/Pensieve-PPO) | BSD-2-Clause, torch branch, commit a1b2579 | Test and training traces, video sizes, the simulator (`fixed_env.py`, ported to `abrbench/sota/pensieve_bench.py`), published per-trace logs of 11 schemes, the pretrained PPO actor (loaded with PyTorch's weights-only loader, converted to `models/sota/pensieve_ppo_actor.npz`) |
| [Sabre](https://github.com/UMass-LIDS/sabre) | BSD-2-Clause, commit 09b03bb | The simulator, its BOLA, BOLA-E, THROUGHPUT and DYNAMIC, the 4G logs and Big Buck Bunny ladder; our algorithms run inside it through `abrbench/sota/sabre_ours.py` |
| [Puffer](https://github.com/StanfordSNR/puffer) | no licence file; read only, commit 24348bb | `src/scripts/ttp.py` (Fugu's predictor training), re-implemented in `abrbench/sota/fugu_ttp.py`; the C++ player code was read, not run |
| [Pensieve](https://github.com/hongzimao/pensieve) | MIT | `test/mpc.py` and `test/bb.py`, read to explain the RobustMPC decision differences |
| dash.js, Shaka Player, hls.js | as served by their CDNs | The real players, in Chrome (`abrbench/realworld.py`, `abrbench/realworld_players.py`) |

```sh
git clone --depth 1 -b torch https://github.com/godka/Pensieve-PPO data/sota/Pensieve-PPO
git clone --depth 1 https://github.com/UMass-LIDS/sabre data/sota/sabre
.venv/bin/python -m abrbench.sota.pensieve_bench     # results/sota_pensieve.md
.venv/bin/python -m abrbench.sota.sabre_bench        # results/sota_sabre.md
.venv/bin/python -m abrbench.sota.fugu_ttp           # results/sota_fugu_ttp.md; needs PyTorch and data/puffer
```
