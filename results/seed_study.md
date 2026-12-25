# Learned algorithms across training seeds

5 training seeds per learned algorithm (seeds 0, 1, 2, 3, 4), each run on the full test matrix and ranked per instance against the 12 hand-designed algorithms (14 algorithms per ranking, as in the main matrix). Values are mean ± standard deviation across seeds, with the range in brackets. RobustMPC's rank moves only because its two learned competitors change.

## Mean rank on seen and unseen network types

| Algorithm | Mode | Seen | Unseen |
|---|---|---|---|
| fugu_lite | VOD | 2.3 ± 0.1 (2.2 to 2.5) | 3.2 ± 0.1 (3.0 to 3.4) |
| fugu_lite | Live | 2.4 ± 0.2 (2.2 to 2.6) | 3.7 ± 0.3 (3.3 to 4.2) |
| fugu_lite | Low-latency live | 5.4 ± 0.6 (4.8 to 6.1) | 6.1 ± 0.7 (5.6 to 7.4) |
| pensieve | VOD | 3.9 ± 0.1 (3.8 to 4.2) | 5.6 ± 0.3 (5.4 to 6.1) |
| pensieve | Live | 3.0 ± 0.1 (2.8 to 3.1) | 5.8 ± 0.5 (5.1 to 6.5) |
| pensieve | Low-latency live | 2.3 ± 0.3 (1.8 to 2.6) | 3.5 ± 0.2 (3.2 to 3.7) |
| robust_mpc | VOD | 3.0 ± 0.1 (2.9 to 3.1) | 2.7 ± 0.0 (2.7 to 2.8) |
| robust_mpc | Live | 3.9 ± 0.0 (3.9 to 4.0) | 3.4 ± 0.0 (3.4 to 3.4) |
| robust_mpc | Low-latency live | 9.8 ± 0.0 (9.7 to 9.8) | 9.5 ± 0.1 (9.4 to 9.6) |

## Mean QoE (core part)

| Algorithm | Mode | Mean QoE |
|---|---|---|
| fugu_lite | VOD | 1.469 ± 0.009 (1.454 to 1.477) |
| fugu_lite | Live | 1.602 ± 0.033 (1.558 to 1.647) |
| fugu_lite | Low-latency live | 0.293 ± 0.136 (0.074 to 0.427) |
| pensieve | VOD | 1.202 ± 0.053 (1.112 to 1.249) |
| pensieve | Live | 1.483 ± 0.041 (1.426 to 1.536) |
| pensieve | Low-latency live | 0.771 ± 0.043 (0.728 to 0.836) |

## QoE change under unseen CDN and protocol conditions

| Mode | Condition | RobustMPC | Fugu-lite | Pensieve |
|---|---|---|---|---|
| VOD | slow_origin | -0.37 ± 0.00 (-0.37 to -0.37) | -0.85 ± 0.05 (-0.91 to -0.80) | -0.43 ± 0.04 (-0.48 to -0.38) |
| VOD | http/1.1-no-keepalive | -0.39 ± 0.00 (-0.39 to -0.39) | -0.46 ± 0.04 (-0.50 to -0.40) | -0.38 ± 0.01 (-0.39 to -0.37) |
| Low-latency live | no_chunked_cdn | -0.22 ± 0.00 (-0.22 to -0.22) | -1.05 ± 0.33 (-1.41 to -0.61) | -2.95 ± 0.17 (-3.20 to -2.76) |
| Low-latency live | slow_origin | -0.08 ± 0.00 (-0.08 to -0.08) | -0.24 ± 0.20 (-0.39 to +0.09) | -1.11 ± 0.13 (-1.25 to -0.94) |

## Do the phase 3 findings hold for every seed?

| Finding | Seeds where it holds |
|---|---|
| Fugu-lite ranks above RobustMPC on seen network types, VOD | 5 of 5 |
| Fugu-lite ranks above RobustMPC on seen network types, live | 5 of 5 |
| RobustMPC ranks above Fugu-lite on unseen network types, VOD | 5 of 5 |
| RobustMPC ranks above Fugu-lite on unseen network types, live | 4 of 5 (fails for seed 1) |
| RobustMPC ranks above Pensieve on unseen network types, VOD and live | 5 of 5 |
| Both learned algorithms rank worse on unseen than on seen types, VOD and live | 5 of 5 |
| Pensieve ranks above RobustMPC in low-latency live (seen and unseen) | 5 of 5 |
| A slow origin costs Fugu-lite at least 3x what it costs RobustMPC, VOD | 0 of 5 (fails for seed 0, 1, 2, 3, 4) |

Guard fallbacks across the learned runs: 0.
