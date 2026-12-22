# Learned algorithms across training seeds

5 training seeds per learned algorithm (seeds 0, 1, 2, 3, 4), each run on the full test matrix and ranked per instance against the nine hand-designed algorithms (11 algorithms per ranking, as in the main matrix). Values are mean ± standard deviation across seeds, with the range in brackets. RobustMPC's rank moves only because its two learned competitors change.

## Mean rank on seen and unseen network types

| Algorithm | Mode | Seen | Unseen |
|---|---|---|---|
| fugu_lite | VOD | 2.4 ± 0.1 (2.2 to 2.5) | 4.0 ± 0.4 (3.5 to 4.5) |
| fugu_lite | Live | 1.9 ± 0.1 (1.9 to 2.1) | 4.3 ± 0.2 (4.1 to 4.7) |
| fugu_lite | Low-latency live | 5.3 ± 2.2 (3.5 to 9.1) | 5.4 ± 0.7 (4.6 to 6.0) |
| pensieve | VOD | 3.6 ± 0.0 (3.5 to 3.6) | 5.1 ± 0.2 (4.9 to 5.3) |
| pensieve | Live | 2.8 ± 0.1 (2.7 to 2.9) | 5.1 ± 0.3 (4.7 to 5.4) |
| pensieve | Low-latency live | 1.3 ± 0.1 (1.2 to 1.3) | 3.1 ± 0.2 (2.9 to 3.2) |
| robust_mpc | VOD | 2.9 ± 0.0 (2.9 to 3.0) | 2.9 ± 0.0 (2.9 to 3.0) |
| robust_mpc | Live | 3.3 ± 0.0 (3.3 to 3.4) | 3.1 ± 0.0 (3.0 to 3.1) |
| robust_mpc | Low-latency live | 7.3 ± 0.3 (6.8 to 7.5) | 6.9 ± 0.1 (6.9 to 7.0) |

## Mean QoE (core part)

| Algorithm | Mode | Mean QoE |
|---|---|---|
| fugu_lite | VOD | 0.774 ± 0.256 (0.326 to 0.936) |
| fugu_lite | Live | 0.829 ± 0.453 (0.047 to 1.220) |
| fugu_lite | Low-latency live | -0.427 ± 0.407 (-1.111 to -0.092) |
| pensieve | VOD | 0.924 ± 0.006 (0.917 to 0.933) |
| pensieve | Live | 1.135 ± 0.047 (1.090 to 1.201) |
| pensieve | Low-latency live | 0.501 ± 0.071 (0.401 to 0.583) |

## QoE change under unseen CDN and protocol conditions

| Mode | Condition | RobustMPC | Fugu-lite | Pensieve |
|---|---|---|---|---|
| VOD | slow_origin | -0.33 ± 0.00 (-0.33 to -0.33) | -1.50 ± 0.07 (-1.63 to -1.45) | -0.40 ± 0.01 (-0.42 to -0.39) |
| VOD | http/1.1-no-keepalive | -0.22 ± 0.00 (-0.22 to -0.22) | -1.16 ± 0.14 (-1.31 to -0.99) | -0.18 ± 0.04 (-0.24 to -0.12) |
| Low-latency live | no_chunked_cdn | -0.25 ± 0.00 (-0.25 to -0.25) | -4.00 ± 1.02 (-5.25 to -2.69) | -2.87 ± 0.32 (-3.24 to -2.49) |
| Low-latency live | slow_origin | -0.08 ± 0.00 (-0.08 to -0.08) | -0.81 ± 0.99 (-1.84 to +0.65) | -1.06 ± 0.24 (-1.34 to -0.83) |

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
