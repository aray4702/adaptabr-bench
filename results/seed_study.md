# Learned algorithms across training seeds

5 training seeds per learned algorithm (seeds 0, 1, 2, 3, 4), each run on the full test matrix and ranked per instance against the nine hand-designed algorithms (11 algorithms per ranking, as in the main matrix). Values are mean ± standard deviation across seeds, with the range in brackets. RobustMPC's rank moves only because its two learned competitors change.

## Mean rank on seen and unseen network types

| Algorithm | Mode | Seen | Unseen |
|---|---|---|---|
| fugu_lite | VOD | 2.4 ± 0.1 (2.2 to 2.5) | 3.4 ± 0.4 (2.9 to 3.8) |
| fugu_lite | Live | 1.9 ± 0.1 (1.9 to 2.1) | 3.5 ± 0.2 (3.3 to 3.9) |
| fugu_lite | Low-latency live | 5.3 ± 2.2 (3.5 to 9.1) | 5.0 ± 0.9 (3.9 to 6.1) |
| pensieve | VOD | 3.6 ± 0.0 (3.5 to 3.6) | 4.6 ± 0.1 (4.6 to 4.9) |
| pensieve | Live | 2.8 ± 0.1 (2.7 to 2.9) | 4.4 ± 0.3 (4.0 to 4.8) |
| pensieve | Low-latency live | 1.3 ± 0.1 (1.2 to 1.4) | 2.4 ± 0.2 (2.2 to 2.7) |
| robust_mpc | VOD | 2.9 ± 0.0 (2.9 to 3.0) | 2.6 ± 0.1 (2.5 to 2.7) |
| robust_mpc | Live | 3.3 ± 0.0 (3.3 to 3.3) | 2.6 ± 0.0 (2.6 to 2.7) |
| robust_mpc | Low-latency live | 7.2 ± 0.3 (6.8 to 7.4) | 7.3 ± 0.1 (7.2 to 7.4) |

## Mean QoE (core part)

| Algorithm | Mode | Mean QoE |
|---|---|---|
| fugu_lite | VOD | 1.113 ± 0.259 (0.667 to 1.300) |
| fugu_lite | Live | 1.271 ± 0.439 (0.496 to 1.538) |
| fugu_lite | Low-latency live | -0.043 ± 0.431 (-0.769 to 0.311) |
| pensieve | VOD | 1.098 ± 0.005 (1.092 to 1.106) |
| pensieve | Live | 1.402 ± 0.023 (1.372 to 1.431) |
| pensieve | Low-latency live | 0.813 ± 0.059 (0.750 to 0.879) |

## QoE change under unseen CDN and protocol conditions

| Mode | Condition | RobustMPC | Fugu-lite | Pensieve |
|---|---|---|---|---|
| VOD | slow_origin | -0.33 ± 0.00 (-0.33 to -0.33) | -1.50 ± 0.07 (-1.63 to -1.45) | -0.40 ± 0.01 (-0.42 to -0.39) |
| VOD | http/1.1-no-keepalive | -0.26 ± 0.00 (-0.26 to -0.26) | -1.09 ± 0.02 (-1.11 to -1.05) | -0.25 ± 0.00 (-0.25 to -0.24) |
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
