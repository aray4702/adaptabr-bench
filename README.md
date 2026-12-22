<img src="assets/icon.svg" width="80" alt="ABR test bench icon">

# ABR test bench

Offline test bench for client-side adaptive bitrate (ABR) selection. See
[project.md](project.md) for goals, scenarios and metrics, and
[RESULTS.md](RESULTS.md) for the current results.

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
