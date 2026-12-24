# Learned algorithms across training seeds

5 training seeds per learned algorithm (seeds 0, 1, 2, 3, 4), each run on the full test matrix and ranked per instance against the nine hand-designed algorithms (11 algorithms per ranking, as in the main matrix). Values are mean ± standard deviation across seeds, with the range in brackets. RobustMPC's rank moves only because its two learned competitors change.

## Mean rank on seen and unseen network types

| Algorithm | Mode | Seen | Unseen |
|---|---|---|---|
| fugu_lite | VOD | 2.5 ± 0.2 (2.3 to 2.7) | 4.5 ± 0.2 (4.1 to 4.7) |
| fugu_lite | Live | 2.3 ± 0.1 (2.1 to 2.5) | 4.4 ± 0.3 (3.9 to 4.7) |
| fugu_lite | Low-latency live | 4.4 ± 1.3 (3.7 to 6.6) | 6.1 ± 1.0 (4.7 to 7.2) |
| pensieve | VOD | 3.6 ± 0.1 (3.5 to 3.8) | 4.6 ± 0.3 (4.4 to 5.1) |
| pensieve | Live | 2.6 ± 0.1 (2.5 to 2.7) | 4.5 ± 0.5 (3.9 to 5.1) |
| pensieve | Low-latency live | 1.6 ± 0.2 (1.3 to 1.7) | 2.3 ± 0.2 (2.0 to 2.5) |
| robust_mpc | VOD | 2.9 ± 0.1 (2.8 to 3.0) | 2.3 ± 0.1 (2.2 to 2.4) |
| robust_mpc | Live | 3.2 ± 0.0 (3.2 to 3.2) | 2.5 ± 0.0 (2.4 to 2.5) |
| robust_mpc | Low-latency live | 7.0 ± 0.2 (6.7 to 7.1) | 6.7 ± 0.1 (6.6 to 6.9) |

## Mean QoE (core part)

| Algorithm | Mode | Mean QoE |
|---|---|---|
| fugu_lite | VOD | -3.828 ± 2.690 (-6.466 to -0.304) |
| fugu_lite | Live | -4.563 ± 1.673 (-5.704 to -1.602) |
| fugu_lite | Low-latency live | -3.287 ± 1.132 (-4.486 to -1.608) |
| pensieve | VOD | 1.202 ± 0.053 (1.112 to 1.249) |
| pensieve | Live | 1.483 ± 0.041 (1.426 to 1.536) |
| pensieve | Low-latency live | 0.771 ± 0.043 (0.728 to 0.836) |

## QoE change under unseen CDN and protocol conditions

| Mode | Condition | RobustMPC | Fugu-lite | Pensieve |
|---|---|---|---|---|
| VOD | slow_origin | -0.37 ± 0.00 (-0.37 to -0.37) | -5.04 ± 1.57 (-6.85 to -2.69) | -0.43 ± 0.04 (-0.48 to -0.38) |
| VOD | http/1.1-no-keepalive | -0.39 ± 0.00 (-0.39 to -0.39) | -3.09 ± 0.23 (-3.47 to -2.87) | -0.38 ± 0.01 (-0.39 to -0.37) |
| Low-latency live | no_chunked_cdn | -0.22 ± 0.00 (-0.22 to -0.22) | -6.16 ± 0.88 (-7.64 to -5.34) | -2.95 ± 0.17 (-3.20 to -2.76) |
| Low-latency live | slow_origin | -0.08 ± 0.00 (-0.08 to -0.08) | -5.68 ± 1.02 (-7.01 to -4.85) | -1.11 ± 0.13 (-1.25 to -0.94) |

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
