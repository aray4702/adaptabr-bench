# Learned algorithms across training seeds

5 training seeds per learned algorithm (seeds 0, 1, 2, 3, 4), each run on the full test matrix and ranked per instance against the nine hand-designed algorithms (11 algorithms per ranking, as in the main matrix). Values are mean ± standard deviation across seeds, with the range in brackets. RobustMPC's rank moves only because its two learned competitors change.

## Mean rank on seen and unseen network types

| Algorithm | Mode | Seen | Unseen |
|---|---|---|---|
| fugu_lite | VOD | 2.5 ± 0.2 (2.3 to 2.7) | 3.9 ± 0.4 (3.2 to 4.3) |
| fugu_lite | Live | 2.0 ± 0.2 (1.8 to 2.3) | 4.3 ± 0.6 (3.4 to 4.9) |
| fugu_lite | Low-latency live | 5.4 ± 2.1 (3.7 to 9.0) | 5.7 ± 0.7 (5.0 to 6.6) |
| pensieve | VOD | 3.5 ± 0.0 (3.4 to 3.5) | 4.7 ± 0.2 (4.6 to 5.0) |
| pensieve | Live | 2.7 ± 0.1 (2.6 to 2.9) | 4.6 ± 0.3 (4.3 to 5.0) |
| pensieve | Low-latency live | 1.5 ± 0.0 (1.4 to 1.5) | 2.3 ± 0.2 (2.0 to 2.5) |
| robust_mpc | VOD | 2.9 ± 0.0 (2.9 to 3.0) | 2.4 ± 0.0 (2.3 to 2.4) |
| robust_mpc | Live | 3.3 ± 0.0 (3.2 to 3.3) | 2.5 ± 0.1 (2.4 to 2.6) |
| robust_mpc | Low-latency live | 6.9 ± 0.3 (6.5 to 7.1) | 6.8 ± 0.1 (6.7 to 6.9) |

## Mean QoE (core part)

| Algorithm | Mode | Mean QoE |
|---|---|---|
| fugu_lite | VOD | 1.287 ± 0.105 (1.111 to 1.387) |
| fugu_lite | Live | 1.427 ± 0.093 (1.267 to 1.483) |
| fugu_lite | Low-latency live | -0.120 ± 0.392 (-0.806 to 0.134) |
| pensieve | VOD | 1.237 ± 0.006 (1.228 to 1.244) |
| pensieve | Live | 1.486 ± 0.021 (1.454 to 1.503) |
| pensieve | Low-latency live | 0.777 ± 0.041 (0.738 to 0.822) |

## QoE change under unseen CDN and protocol conditions

| Mode | Condition | RobustMPC | Fugu-lite | Pensieve |
|---|---|---|---|---|
| VOD | slow_origin | -0.37 ± 0.00 (-0.37 to -0.37) | -1.44 ± 0.06 (-1.50 to -1.33) | -0.44 ± 0.02 (-0.46 to -0.40) |
| VOD | http/1.1-no-keepalive | -0.39 ± 0.00 (-0.39 to -0.39) | -1.90 ± 0.29 (-2.21 to -1.45) | -0.38 ± 0.01 (-0.40 to -0.37) |
| Low-latency live | no_chunked_cdn | -0.22 ± 0.00 (-0.22 to -0.22) | -3.58 ± 1.26 (-4.79 to -1.95) | -3.06 ± 0.21 (-3.37 to -2.84) |
| Low-latency live | slow_origin | -0.08 ± 0.00 (-0.08 to -0.08) | -0.55 ± 1.14 (-1.56 to +1.25) | -1.10 ± 0.21 (-1.43 to -0.91) |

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
