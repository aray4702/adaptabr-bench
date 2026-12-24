# Learned algorithms across training seeds

5 training seeds per learned algorithm (seeds 0, 1, 2, 3, 4), each run on the full test matrix and ranked per instance against the nine hand-designed algorithms (11 algorithms per ranking, as in the main matrix). Values are mean ± standard deviation across seeds, with the range in brackets. RobustMPC's rank moves only because its two learned competitors change.

## Mean rank on seen and unseen network types

| Algorithm | Mode | Seen | Unseen |
|---|---|---|---|
| fugu_lite | VOD | 2.4 ± 0.2 (2.3 to 2.7) | 4.0 ± 0.3 (3.6 to 4.2) |
| fugu_lite | Live | 2.3 ± 0.1 (2.1 to 2.4) | 3.9 ± 0.3 (3.4 to 4.1) |
| fugu_lite | Low-latency live | 5.1 ± 0.9 (4.3 to 6.7) | 5.4 ± 0.7 (4.7 to 6.3) |
| pensieve | VOD | 3.6 ± 0.1 (3.5 to 3.8) | 4.7 ± 0.3 (4.5 to 5.1) |
| pensieve | Live | 2.6 ± 0.1 (2.5 to 2.7) | 4.5 ± 0.5 (4.0 to 5.2) |
| pensieve | Low-latency live | 1.5 ± 0.1 (1.3 to 1.6) | 2.3 ± 0.2 (2.0 to 2.5) |
| robust_mpc | VOD | 2.9 ± 0.1 (2.8 to 3.0) | 2.4 ± 0.1 (2.3 to 2.4) |
| robust_mpc | Live | 3.2 ± 0.0 (3.2 to 3.2) | 2.5 ± 0.0 (2.4 to 2.5) |
| robust_mpc | Low-latency live | 7.0 ± 0.1 (6.7 to 7.1) | 6.8 ± 0.1 (6.7 to 6.9) |

## Mean QoE (core part)

| Algorithm | Mode | Mean QoE |
|---|---|---|
| fugu_lite | VOD | 1.225 ± 0.046 (1.190 to 1.306) |
| fugu_lite | Live | 1.304 ± 0.101 (1.237 to 1.480) |
| fugu_lite | Low-latency live | -0.254 ± 0.156 (-0.457 to -0.095) |
| pensieve | VOD | 1.202 ± 0.053 (1.112 to 1.249) |
| pensieve | Live | 1.483 ± 0.041 (1.426 to 1.536) |
| pensieve | Low-latency live | 0.771 ± 0.043 (0.728 to 0.836) |

## QoE change under unseen CDN and protocol conditions

| Mode | Condition | RobustMPC | Fugu-lite | Pensieve |
|---|---|---|---|---|
| VOD | slow_origin | -0.37 ± 0.00 (-0.37 to -0.37) | -3.66 ± 0.84 (-4.72 to -2.44) | -0.43 ± 0.04 (-0.48 to -0.38) |
| VOD | http/1.1-no-keepalive | -0.39 ± 0.00 (-0.39 to -0.39) | -1.24 ± 0.36 (-1.80 to -0.82) | -0.38 ± 0.01 (-0.39 to -0.37) |
| Low-latency live | no_chunked_cdn | -0.22 ± 0.00 (-0.22 to -0.22) | -4.30 ± 0.48 (-4.79 to -3.58) | -2.95 ± 0.17 (-3.20 to -2.76) |
| Low-latency live | slow_origin | -0.08 ± 0.00 (-0.08 to -0.08) | -3.15 ± 1.05 (-4.35 to -1.48) | -1.11 ± 0.13 (-1.25 to -0.94) |

## Do the phase 3 findings hold for every seed?

| Finding | Seeds where it holds |
|---|---|
| Fugu-lite ranks above RobustMPC on seen network types, VOD | 5 of 5 |
| Fugu-lite ranks above RobustMPC on seen network types, live | 5 of 5 |
| RobustMPC ranks above Fugu-lite on unseen network types, VOD | 5 of 5 |
| RobustMPC ranks above Fugu-lite on unseen network types, live | 5 of 5 |
| RobustMPC ranks above Pensieve on unseen network types, VOD and live | 5 of 5 |
| Both learned algorithms rank worse on unseen than on seen types, VOD and live | 5 of 5 |
| Pensieve ranks above RobustMPC in low-latency live (seen and unseen) | 5 of 5 |
| A slow origin costs Fugu-lite at least 3x what it costs RobustMPC, VOD | 5 of 5 |

Guard fallbacks across the learned runs: 0.
