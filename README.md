<img src="assets/icon.svg" width="80" alt="ABR test bench icon">

# ABR test bench

Offline test bench for client-side adaptive bitrate (ABR) selection: six
algorithms compared on the same bandwidth traces, with confidence intervals.

## Comparison results

VOD, chunk-level simulation; 780 sessions. Bars are means, whiskers are 95%
bootstrap confidence intervals.

![QoE, bitrate, stall time and switches for six ABR algorithms across four bandwidth scenarios](results/mvp_chart.png)

Mean QoE per segment (higher is better). **Bold** is the best in each scenario;
"≈" marks a difference from the best that is not significant at 95%.

| Scenario | throughput | bba-pensieve | bba0 | bola | robust_mpc | dashjs-dynamic |
|---|---|---|---|---|---|---|
| step_drop | 2.150 | 2.459 ≈ | **2.491** | 2.486 ≈ | 2.310 | 1.999 |
| oscillation | 1.638 | 1.348 | 1.739 ≈ | 1.352 | **1.778** | 1.708 ≈ |
| markov | 1.268 | 1.538 ≈ | 1.423 | 1.517 | **1.644** | 1.305 |
| belgium_4g | 1.865 | 2.071 | 2.251 | 2.052 | **2.355** | 2.146 ≈ |

- **No single winner.** RobustMPC is best on three of four scenarios; the
  buffer-based algorithms win on a sudden bandwidth drop.
- **BOLA ≈ simple BBA** on every scenario here, including heavy switching on
  oscillating bandwidth (34 switches per session).
- **The dash.js hybrid switches least** (6–7 per session, against 9–34) at the
  cost of about 400–450 kbps of bitrate; on real 4G it ties RobustMPC.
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
| `abrbench/algorithms/` | `ThroughputRule`, `BBA` (Pensieve's simplified BBA, `bba-pensieve`), `BBA0` (paper BBA-0 with hysteresis), `BOLA`, `RobustMPC`, `DashDynamic` (dash.js default throughput/BOLA hybrid); `GuardedAlgorithm` (fallback + decision timing) |
| `assets/icon.svg` | Project icon |
| `abrbench/sim/network.py` | Piecewise-constant bandwidth trace + RTT; outages are zero-bandwidth pieces |
| `abrbench/sim/cdn.py` | CDN model hook (MVP: every request hits) |
| `abrbench/sim/protocol.py` | Protocol model hook (MVP: HTTP/1.1 keep-alive, 2-RTT handshake) |
| `abrbench/sim/video.py` | Bitrate ladder and per-segment sizes (synthetic VBR) |
| `abrbench/sim/player.py` | Chunk-level VOD player loop |
| `abrbench/sim/metrics.py` | Six VOD metrics + linear QoE |
| `abrbench/traces.py` | Synthetic dynamic-bandwidth traces; Ghent 4G and Pensieve-format loaders |
| `abrbench/stats.py` | Bootstrap confidence intervals, paired differences |
| `abrbench/report.py` | Summary tables and the Matplotlib chart |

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
