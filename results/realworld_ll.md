# Real-world check: dash.js L2A and LoL+ in Chrome vs the simulator

dash.js 5.3.0 plays the DASH-IF low-latency test stream https://livesim2.dashif.org/livesim2/chunkdur_1/ato_7/testpic4_8s/Manifest.mpd (levels 306, 607, 1203 kbps; 8 s segments in 1 s chunks; target latency 3.5 s) in headless Google Chrome for 180 s per run, with one ABR rule active and its catch-up mode, playback rate within ±10%. Chrome's throttling replays a bench trace scaled by 0.4 every 0.5 s and adds 80 ms per request. The simulator runs the bench's model of the same rule in low-latency live on the same trace with the stream's ladder and measured segment sizes (V300 305 kB, V600 604 kB, V1200 1204 kB, A48 55 kB).

| Rule | Trace | Bitrate kbps real / sim | Switches real / sim | Stall s real / sim | Latency s real / sim | Mean rate change real / sim | Same quality | Within one level |
|---|---|---|---|---|---|---|---|---|
| l2a | markov | 905 / 593 | 6 / 7 | 60.6 / 23.6 | 6.54 / 8.62 | 0.032 / 0.090 | 55% | 80% |
| lolp | markov | 471 / 484 | 4 / 8 | 53.4 / 22.1 | 5.53 / 8.73 | 0.039 / 0.092 | 50% | 100% |
| l2a | step_drop | 1017 / 979 | 4 / 3 | 77.7 / 41.8 | 14.75 / 10.43 | 0.015 / 0.082 | 81% | 94% |
| lolp | step_drop | 643 / 988 | 10 / 7 | 79.9 / 53.3 | 15.15 / 12.32 | 0.048 / 0.098 | 38% | 69% |
| l2a | oscillation | 810 / 557 | 9 / 5 | 17.9 / 0.0 | 4.57 / 5.14 | 0.052 / 0.042 | 45% | 95% |
| lolp | oscillation | 319 / 394 | 1 / 8 | 0.0 / 0.0 | 3.70 / 5.31 | 0.014 / 0.060 | 65% | 100% |

Qualities are compared segment by segment in download order over the segments both played. Latency is dash.js's getCurrentLiveLatency() sampled every 0.5 s after playback starts; the simulator's is its mean live latency. Unthrottled speed measured before the runs: 5.7 Mbps.
