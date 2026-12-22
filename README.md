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

30,228 sessions across the five test dimensions. Each cell is an algorithm's
mean rank within the same scenario instance (1 = best of 11, by QoE).

![Mean rank per algorithm by mode, network category and behaviour](results/matrix_ranks.png)

Network types the learned algorithms were trained on ("seen") are split
from those they never saw ("unseen"):

| Algorithm | VOD seen | VOD unseen | Live seen | Live unseen | Low-latency seen | Low-latency unseen |
|---|---|---|---|---|---|---|
| throughput | 8.6 | 7.6 | 7.1 | 5.9 | 5.9 | 5.6 |
| bba-pensieve | 5.1 | 5.3 | 7.3 | 7.5 | 8.6 | 7.7 |
| robust_mpc | 3.0 | **3.0** | 3.3 | **3.1** | 7.4 | 7.0 |
| bba0 | 3.2 | 3.6 | 4.6 | 5.3 | 8.6 | 7.7 |
| bola | 5.5 | 5.6 | 8.4 | 8.0 | 8.6 | 7.7 |
| dashjs-dynamic | 7.8 | 7.4 | 6.3 | 5.2 | 2.6 | 3.6 |
| hlsjs | 9.4 | 7.8 | 8.4 | 6.7 | 4.3 | 4.8 |
| shaka | 9.0 | 8.6 | 7.2 | 6.8 | 4.8 | 5.6 |
| exoplayer | 8.8 | 8.3 | 8.8 | 8.3 | 9.9 | 8.6 |
| fugu_lite (learned) | **2.2** | 3.9 | **1.9** | 4.2 | 4.0 | 4.6 |
| pensieve (learned) | 3.6 | 5.0 | 2.7 | 5.0 | **1.3** | **3.2** |

- **Learned algorithms win where they were trained, not elsewhere.** The
  Fugu-style hybrid leads VOD and live on seen network types, and Pensieve
  leads low-latency live. On unseen network types RobustMPC leads. An
  unfamiliar CDN problem (slow origin, node failure) or no connection reuse
  costs the hybrid 4–6 times what it costs RobustMPC. These findings hold
  for all 5 training seeds tried; how badly the hybrid fails on unfamiliar
  networks varies from seed to seed.
- **Among the hand-designed rules, the winner depends on the mode.**
  RobustMPC leads VOD and live. In low-latency live, chunked delivery makes
  whole-segment throughput look slow; only the dash.js hybrid times chunks,
  and it leads.
- **Seeks and joins:** buffer-based logic and RobustMPC restart in about 1 s;
  throughput-driven rules reuse old estimates and take 2.8–4.0 s.
- **CDN:** a slow origin or overloaded edge costs far more than a low hit
  rate. **Protocol:** losing keep-alive hurts; HTTP/3 changes little here.
- A [per-trace diagnosis](RESULTS.md#per-trace-diagnosis-train_0003) shows the
  biggest 4G stall comes from buffer-based algorithms keeping only 17–20 s of
  buffer before a 49 s outage.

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
| step_drop | 2.150 | 2.459 ≈ | **2.491** | 2.486 ≈ | 2.310 | 1.992 |
| oscillation | 1.638 | 1.348 | 1.739 ≈ | 1.352 | **1.778** | 1.740 ≈ |
| markov | 1.268 | 1.538 ≈ | 1.423 | 1.517 | **1.644** | 1.383 |
| belgium_4g | 1.865 | 2.071 | 2.251 | 2.052 | **2.355** | 2.154 ≈ |

- **No single winner.** RobustMPC is best on three of four scenarios under
  these weights; the buffer-based algorithms win on a sudden bandwidth drop.
- **The top group mostly survives other QoE weights; the order below it
  doesn't.** Under the Pensieve paper's log and HD weightings, the winner
  above is still best or tied in 11 of 12 cases, but lower ranks reshuffle
  (Kendall τ 0.33–1.00).
- **BOLA ≈ simple BBA** on every scenario here, including heavy switching on
  oscillating bandwidth (34 switches per session).
- **The dash.js hybrid switches least** (6–8 per session, against 9–34) at the
  cost of 190–670 kbps of bitrate; on real 4G it ties RobustMPC.
- **BBA-0's hysteresis** cuts switching by 25–45% but adds stalls with a short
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
.venv/bin/python -m abrbench.matrix                   # full test matrix, ~2 min on 8 cores -> results/matrix_*
.venv/bin/python -m abrbench.matrix --modes vod --parts core --seeds 1   # a quick subset
.venv/bin/python -m abrbench.diagnose --ghent train_0003  # per-trace timeline -> results/diagnose_*
.venv/bin/python -m abrbench.site                    # rebuild the website in docs/ from the Markdown
```

Retraining the learned algorithms needs PyTorch (about 700 MB installed); the
trained models in `models/` run without it:

```sh
.venv/bin/pip install --no-cache-dir -r requirements-train.txt
.venv/bin/python -m abrbench.learned.train_fugu       # ~1 min on 8 cores
.venv/bin/python -m abrbench.learned.train_pensieve   # ~4 min on 8 cores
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
| `abrbench/sim/protocol.py` | Protocol models: handshakes, keep-alive, HTTP/3 0-RTT and connection migration, Cubic (Mathis loss cap) or BBR |
| `abrbench/sim/video.py` | Bitrate ladder and per-segment sizes (synthetic VBR) |
| `abrbench/sim/player.py` | Event-driven player for VOD, live and low-latency live: chunked delivery, catch-up, seeks, pauses, swipes, channel switches |
| `abrbench/sim/metrics.py` | VOD metrics, live latency and catch-up metrics, CDN and protocol diagnostics; linear, log and HD QoE |
| `abrbench/scenarios.py` | The test matrix: 24 networks, 12 CDN conditions, 7 protocols, 12 behaviours, and the reduced case list |
| `abrbench/matrix.py`, `matrix_report.py` | Parallel matrix runner; rank and paired-difference summary and charts |
| `abrbench/diagnose.py` | Per-trace timeline and stall explanation |
| `abrbench/splits.py` | Train / validation / test / out-of-distribution split for learned algorithms |
| `abrbench/learned/` | `FuguLite` (learned download-time predictor + expected-QoE MPC), `Pensieve` (PPO policy); NumPy inference; `train_fugu.py`, `train_pensieve.py` (PyTorch) |
| `models/` | Trained weights (`fugu_lite.npz`, `pensieve.npz`; `seeds/` for training seeds 0–4), loaded with NumPy |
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
the only non-deterministic column.

## License

MIT. See [LICENSE](LICENSE). The Ghent 4G dataset is not covered; it is
downloaded from its authors and keeps their terms.
