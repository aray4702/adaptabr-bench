# Learned algorithms across training seeds

5 training seeds per learned algorithm (seeds 0, 1, 2, 3, 4), each run on the full test matrix and ranked per instance against the 12 hand-designed algorithms (14 algorithms per ranking, as in the main matrix). Values are mean ± standard deviation across seeds, with the range in brackets. RobustMPC's rank moves only because its two learned competitors change.

## Mean rank on seen and unseen network types

| Algorithm | Mode | Seen | Unseen |
|---|---|---|---|
| fugu_lite | VOD | 2.3 ± 0.1 (2.2 to 2.5) | 3.2 ± 0.1 (3.0 to 3.4) |
| fugu_lite | Live | 2.4 ± 0.2 (2.2 to 2.6) | 4.2 ± 0.3 (3.9 to 4.6) |
| fugu_lite | Low-latency live | 5.4 ± 0.6 (4.8 to 6.1) | 6.0 ± 0.8 (5.4 to 7.3) |
| pensieve | VOD | 3.9 ± 0.1 (3.8 to 4.2) | 5.6 ± 0.3 (5.3 to 5.9) |
| pensieve | Live | 3.0 ± 0.1 (2.8 to 3.1) | 5.6 ± 0.5 (4.9 to 6.2) |
| pensieve | Low-latency live | 2.3 ± 0.3 (1.8 to 2.6) | 3.8 ± 0.2 (3.5 to 3.9) |
| robust_mpc | VOD | 3.0 ± 0.1 (2.9 to 3.1) | 2.5 ± 0.0 (2.5 to 2.5) |
| robust_mpc | Live | 3.9 ± 0.0 (3.9 to 4.0) | 3.1 ± 0.0 (3.0 to 3.1) |
| robust_mpc | Low-latency live | 9.8 ± 0.0 (9.7 to 9.8) | 9.4 ± 0.1 (9.3 to 9.4) |

## Mean QoE (core part)

| Algorithm | Mode | Mean QoE |
|---|---|---|
| fugu_lite | VOD | 1.625 ± 0.011 (1.608 to 1.634) |
| fugu_lite | Live | 1.696 ± 0.030 (1.653 to 1.737) |
| fugu_lite | Low-latency live | 0.572 ± 0.136 (0.352 to 0.706) |
| pensieve | VOD | 1.394 ± 0.015 (1.380 to 1.419) |
| pensieve | Live | 1.623 ± 0.019 (1.605 to 1.655) |
| pensieve | Low-latency live | 1.010 ± 0.058 (0.951 to 1.100) |

## QoE change under unseen CDN and protocol conditions

| Mode | Condition | RobustMPC | Fugu-lite | Pensieve |
|---|---|---|---|---|
| VOD | slow_origin | -0.37 ± 0.00 (-0.37 to -0.37) | -0.85 ± 0.05 (-0.91 to -0.80) | -0.43 ± 0.04 (-0.48 to -0.38) |
| VOD | http/1.1-no-keepalive | -0.39 ± 0.00 (-0.39 to -0.39) | -0.47 ± 0.03 (-0.51 to -0.42) | -0.38 ± 0.01 (-0.39 to -0.37) |
| Low-latency live | no_chunked_cdn | -0.22 ± 0.00 (-0.22 to -0.22) | -1.05 ± 0.33 (-1.41 to -0.61) | -2.95 ± 0.17 (-3.20 to -2.76) |
| Low-latency live | slow_origin | -0.08 ± 0.00 (-0.08 to -0.08) | -0.24 ± 0.20 (-0.39 to +0.09) | -1.11 ± 0.13 (-1.25 to -0.94) |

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
| A slow origin costs Fugu-lite at least 3x what it costs RobustMPC, VOD | 0 of 5 (fails for seed 0, 1, 2, 3, 4) |

Guard fallbacks across the learned runs: 0.
