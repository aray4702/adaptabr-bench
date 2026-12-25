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

### Test matrix: 11 algorithms, 3 playback modes

30,228 sessions across the five test dimensions, on simulator 0.3.0, whose
transport model is fitted to 567 real TCP and QUIC sessions. Each cell is an
algorithm's mean rank within the same scenario instance (1 = best of 11, by
QoE).

![Mean rank per algorithm by mode, network category and behaviour](results/matrix_ranks.png)

Network types the learned algorithms were trained on ("seen") are split
from those they never saw ("unseen"):

| Algorithm | VOD seen | VOD unseen | Live seen | Live unseen | Low-latency seen | Low-latency unseen |
|---|---|---|---|---|---|---|
| throughput | 8.5 | 7.8 | 7.0 | 6.2 | 5.9 | 5.9 |
| bba-pensieve | 4.9 | 4.6 | 7.1 | 6.9 | 8.6 | 8.2 |
| robust_mpc | 2.9 | **2.3** | 3.2 | **2.5** | 7.1 | 6.9 |
| bba0 | 3.1 | 3.0 | 4.4 | 4.6 | 8.6 | 8.2 |
| bola | 5.4 | 5.4 | 8.0 | 7.9 | 8.6 | 8.2 |
| dashjs-dynamic | 7.9 | 8.2 | 6.1 | 6.3 | 2.4 | 3.1 |
| hlsjs | 9.1 | 8.2 | 8.6 | 7.3 | 4.5 | 4.5 |
| shaka | 9.6 | 9.5 | 8.0 | 7.6 | 5.1 | 5.3 |
| exoplayer | 8.6 | 8.3 | 8.6 | 8.4 | 9.7 | 8.9 |
| fugu_lite (learned) | **2.4** | 4.1 | **2.3** | 3.8 | 3.8 | 4.2 |
| pensieve (learned) | 3.6 | 4.7 | 2.7 | 4.7 | **1.7** | **2.5** |

- **Learned algorithms win where they were trained, not elsewhere.** The
  Fugu-style hybrid leads VOD and live on seen network types, and Pensieve
  leads low-latency live. On unseen network types RobustMPC leads. The
  hybrid fails where its predictor meets inputs it never trained on.
  Retrained on the calibrated simulator, it expected 3 s downloads right
  after 57 s ones on a GEO satellite link with 1% loss and stalled about
  9 minutes per VOD session. Since version 2 it floors each prediction at
  half the time recent throughput implies, which brings that to 21 s
  (RobustMPC 17 s) without changing results elsewhere in VOD and live;
  version 3 measures that throughput without chunked delivery's idle gaps,
  so the floor doesn't hold it back in low-latency live. Slow CDN origins, node failures and no
  connection reuse still cost it 3–35 times what they cost RobustMPC.
  These findings hold for all 5 training seeds tried. Tuning Pensieve's
  exploration and training the predictor partly on real downloads narrow
  the unseen-network gap.
- **Among the hand-designed rules, the winner depends on the mode.**
  RobustMPC leads VOD and live. In low-latency live, chunked delivery makes
  whole-segment throughput look slow; only the dash.js hybrid times chunks,
  and it leads.
- **Seeks and joins:** buffer-based logic and RobustMPC restart in about 1 s;
  throughput-driven rules reuse old estimates and take 2.7–3.9 s.
- **Cancelling slow downloads** (as real dash.js, hls.js and Shaka do)
  helps after a lasting drop, but false alarms on short interruptions and
  lost bitrate leave the players' QoE and ranks slightly lower.
- **CDN:** a slow origin or overloaded edge costs far more than a low hit
  rate. **Protocol:** losing keep-alive hurts, most on satellite links;
  BBR gains +0.30 in VOD, on loss, reordering and satellite links. HTTP/3
  costs 0.23, almost all from reordering, but that is the measured
  behaviour of aioquic, not of HTTP/3 in general.
- A [per-trace diagnosis](RESULTS.md#per-trace-diagnosis-train_0003) shows the
  biggest 4G stall comes from buffer-based algorithms keeping only 17–18 s of
  buffer before a 49 s outage.

### Checked against reality and the state of the art

- **Real TCP and QUIC** ([108 packet-level sessions](RESULTS.md#validation-real-tcp-and-quic)):
  clean links match; the original simulator was too optimistic about
  reordering and satellite links and got HTTP/3 wrong in both directions.
  The check also found a simulator bug (fixed in 0.2.0).
- **Calibrated transport model** ([simulator 0.3.0](RESULTS.md#calibrated-transport-model-030)):
  fitted to 26,222 real downloads from 567 sessions, it cuts the error on
  held-out sessions from 0.33 to 0.14 QoE and from 289 to 75 kbps, close to
  the difference between two real runs of the same case (0.12, 60 kbps).
  Rankings move by at most 0.6.
- **Real BBR** ([88 Cubic/BBR pairs in a Linux VM](RESULTS.md#bbr-on-real-tcp)):
  BBR on the video server adds +0.40 QoE on average, as the simulator
  predicts (+0.41 calibrated, +0.38 before), and every algorithm gains,
  buffer-based ones included. The original model missed BBR's gains on
  satellite links and with reordering, and a −0.38 cost with a deep shared
  router queue; the calibrated one has all three.
- **Real players** ([dash.js, Shaka, hls.js in Chrome](RESULTS.md#validation-real-players)):
  77–100% of segments are within one quality step of our models. Once the
  models cancel slow downloads as the players do, they stall 0–1.6 s on
  the traces where the real players never stall (2.6–12 s before).
  Matching each player's real buffer rule mattered as much as its bitrate
  rule.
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
  predictor is off by 125% on real Puffer downloads, against 20% for a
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
.venv/bin/python -m abrbench.matrix                   # full test matrix, ~4 min on 8 cores -> results/matrix_*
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
.venv/bin/pip install playwright                     # real players in your installed Chrome
.venv/bin/python -m abrbench.realworld               # dash.js
.venv/bin/python -m abrbench.realworld_players       # Shaka and hls.js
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
| `abrbench/algorithms/` | `ThroughputRule`, `BBA` (Pensieve's simplified BBA, `bba-pensieve`), `BBA0` (paper BBA-0 with hysteresis), `BOLA`, `RobustMPC`, `DashDynamic` (dash.js default throughput/BOLA hybrid with InsufficientBufferRule); `players.py`: `HlsJs`, `Shaka`, `ExoPlayer`; `GuardedAlgorithm` (fallback + decision timing) |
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
| `abrbench/learned/puffer.py`, `predictor_study.py`, `variant_study.py` | Real Puffer data for the predictor; predictor variants; every learned variant on the matrix |
| `abrbench/packet/` | Packet-level layer: real HTTPS/TCP and HTTP/3 through netem in Docker (or, for BBR, in a Lima Ubuntu VM), compared with the simulator; `calibrate.py` fits the transport model to its sessions |
| `abrbench/realworld.py`, `realworld_players.py` | Real dash.js, Shaka and hls.js in headless Chrome against throttled bench traces |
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
the only non-deterministic column. The current simulator is 0.3.0;
`--transport legacy` reproduces 0.2.0's matrix exactly.

## License

MIT. See [LICENSE](LICENSE). The Ghent 4G dataset, the Puffer data and the
reference code in `data/sota/` are not covered and not included; they are
downloaded from their authors and keep their terms. The converted
Pensieve-PPO model in `models/sota/` keeps its BSD-2-Clause licence (see
`models/sota/README.md`).
