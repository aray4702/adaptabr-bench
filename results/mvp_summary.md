# MVP results

VOD, chunk-level simulation, every request a CDN hit, HTTP/1.1. 780 runs.
Values are means over n trace instances, with 95% percentile-bootstrap confidence intervals
in brackets. Higher is better for QoE and bitrate; lower for the rest. belgium_4g uses the
Ghent 4G/LTE logs with bandwidth scaled by 0.1 (see data/belgium_4g/README.md).

## step_drop (n = 30)

| Algorithm | QoE per segment | Average bitrate (kbps) | Stall time (s) | Automatic switches | Stalls | Startup delay (s) |
|---|---|---|---|---|---|---|
| throughput@1 | 2.150 [1.919, 2.383] | 2507 [2244, 2776] | 1.58 [0.74, 2.62] | 8.0 [7.4, 8.7] | 0.77 [0.40, 1.17] | 0.50 [0.47, 0.52] |
| bba-pensieve@1 | 2.459 [2.197, 2.718] | 3082 [2893, 3259] | 2.11 [0.95, 3.36] | 16.5 [13.8, 19.1] | 0.43 [0.23, 0.63] | 0.50 [0.47, 0.52] |
| robust_mpc@1 | 2.310 [2.085, 2.515] | 2790 [2653, 2924] | 2.02 [0.94, 3.34] | 9.1 [8.5, 9.7] | 0.37 [0.20, 0.57] | 0.50 [0.47, 0.52] |
| bba0@1 | 2.491 [2.250, 2.730] | 3134 [2953, 3313] | 3.61 [2.27, 5.15] | 12.1 [10.8, 13.3] | 0.80 [0.57, 1.10] | 0.50 [0.47, 0.52] |
| bola@1 | 2.486 [2.258, 2.714] | 3040 [2844, 3222] | 1.66 [0.60, 3.02] | 16.4 [13.6, 19.2] | 0.30 [0.13, 0.47] | 0.50 [0.47, 0.52] |
| dashjs-dynamic@3 | 1.912 [1.736, 2.089] | 2207 [2020, 2391] | 0.03 [0.00, 0.09] | 7.2 [6.5, 8.0] | 0.07 [0.00, 0.17] | 0.50 [0.47, 0.52] |

Paired QoE difference (same trace instances and seeds):

| Comparison | Mean difference [95% CI] | CI excludes 0? |
|---|---|---|
| throughput@1 − bba-pensieve@1 | -0.310 [-0.439, -0.178] | yes, bba-pensieve@1 higher |
| throughput@1 − robust_mpc@1 | -0.160 [-0.270, -0.040] | yes, robust_mpc@1 higher |
| throughput@1 − bba0@1 | -0.341 [-0.470, -0.206] | yes, bba0@1 higher |
| throughput@1 − bola@1 | -0.336 [-0.449, -0.208] | yes, bola@1 higher |
| throughput@1 − dashjs-dynamic@3 | +0.238 [+0.123, +0.359] | yes, throughput@1 higher |
| bba-pensieve@1 − robust_mpc@1 | +0.149 [+0.045, +0.254] | yes, bba-pensieve@1 higher |
| bba-pensieve@1 − bba0@1 | -0.032 [-0.126, +0.063] | no |
| bba-pensieve@1 − bola@1 | -0.027 [-0.137, +0.104] | no |
| bba-pensieve@1 − dashjs-dynamic@3 | +0.547 [+0.377, +0.723] | yes, bba-pensieve@1 higher |
| robust_mpc@1 − bba0@1 | -0.181 [-0.293, -0.065] | yes, bba0@1 higher |
| robust_mpc@1 − bola@1 | -0.176 [-0.289, -0.056] | yes, bola@1 higher |
| robust_mpc@1 − dashjs-dynamic@3 | +0.398 [+0.275, +0.518] | yes, robust_mpc@1 higher |
| bba0@1 − bola@1 | +0.005 [-0.112, +0.134] | no |
| bba0@1 − dashjs-dynamic@3 | +0.579 [+0.415, +0.738] | yes, bba0@1 higher |
| bola@1 − dashjs-dynamic@3 | +0.574 [+0.421, +0.725] | yes, bola@1 higher |

## oscillation (n = 30)

| Algorithm | QoE per segment | Average bitrate (kbps) | Stall time (s) | Automatic switches | Stalls | Startup delay (s) |
|---|---|---|---|---|---|---|
| throughput@1 | 1.638 [1.554, 1.716] | 1911 [1823, 1997] | 0.09 [0.00, 0.27] | 12.0 [10.1, 13.9] | 0.03 [0.00, 0.10] | 0.55 [0.52, 0.57] |
| bba-pensieve@1 | 1.348 [1.238, 1.466] | 2343 [2236, 2458] | 0.14 [0.00, 0.41] | 33.0 [31.3, 34.6] | 0.10 [0.00, 0.27] | 0.55 [0.52, 0.57] |
| robust_mpc@1 | 1.778 [1.692, 1.871] | 2280 [2187, 2372] | 0.20 [0.01, 0.48] | 13.8 [12.2, 15.3] | 0.13 [0.03, 0.27] | 0.55 [0.52, 0.57] |
| bba0@1 | 1.739 [1.618, 1.861] | 2376 [2268, 2488] | 0.40 [0.09, 0.80] | 21.8 [19.7, 23.7] | 0.57 [0.20, 0.97] | 0.55 [0.52, 0.57] |
| bola@1 | 1.352 [1.235, 1.473] | 2324 [2219, 2434] | 0.00 [0.00, 0.00] | 34.1 [32.4, 35.7] | 0.00 [0.00, 0.00] | 0.55 [0.52, 0.57] |
| dashjs-dynamic@3 | 1.672 [1.570, 1.781] | 1945 [1855, 2049] | 0.38 [0.11, 0.75] | 6.9 [6.2, 7.6] | 0.37 [0.17, 0.60] | 0.55 [0.52, 0.57] |

Paired QoE difference (same trace instances and seeds):

| Comparison | Mean difference [95% CI] | CI excludes 0? |
|---|---|---|
| throughput@1 − bba-pensieve@1 | +0.290 [+0.207, +0.372] | yes, throughput@1 higher |
| throughput@1 − robust_mpc@1 | -0.140 [-0.225, -0.054] | yes, robust_mpc@1 higher |
| throughput@1 − bba0@1 | -0.101 [-0.197, -0.003] | yes, bba0@1 higher |
| throughput@1 − bola@1 | +0.286 [+0.204, +0.373] | yes, throughput@1 higher |
| throughput@1 − dashjs-dynamic@3 | -0.034 [-0.108, +0.043] | no |
| bba-pensieve@1 − robust_mpc@1 | -0.430 [-0.530, -0.329] | yes, robust_mpc@1 higher |
| bba-pensieve@1 − bba0@1 | -0.391 [-0.496, -0.290] | yes, bba0@1 higher |
| bba-pensieve@1 − bola@1 | -0.003 [-0.057, +0.050] | no |
| bba-pensieve@1 − dashjs-dynamic@3 | -0.324 [-0.389, -0.256] | yes, dashjs-dynamic@3 higher |
| robust_mpc@1 − bba0@1 | +0.039 [-0.014, +0.089] | no |
| robust_mpc@1 − bola@1 | +0.427 [+0.304, +0.546] | yes, robust_mpc@1 higher |
| robust_mpc@1 − dashjs-dynamic@3 | +0.106 [+0.007, +0.206] | yes, robust_mpc@1 higher |
| bba0@1 − bola@1 | +0.387 [+0.265, +0.516] | yes, bba0@1 higher |
| bba0@1 − dashjs-dynamic@3 | +0.067 [-0.029, +0.168] | no |
| bola@1 − dashjs-dynamic@3 | -0.321 [-0.407, -0.240] | yes, dashjs-dynamic@3 higher |

## markov (n = 30)

| Algorithm | QoE per segment | Average bitrate (kbps) | Stall time (s) | Automatic switches | Stalls | Startup delay (s) |
|---|---|---|---|---|---|---|
| throughput@1 | 1.268 [1.066, 1.489] | 1615 [1440, 1812] | 0.62 [0.02, 1.48] | 11.1 [10.5, 11.9] | 0.23 [0.03, 0.50] | 1.21 [0.90, 1.56] |
| bba-pensieve@1 | 1.538 [1.315, 1.778] | 2184 [1974, 2394] | 0.71 [0.27, 1.24] | 23.7 [21.5, 25.9] | 0.40 [0.17, 0.63] | 1.21 [0.90, 1.56] |
| robust_mpc@1 | 1.644 [1.415, 1.882] | 2097 [1884, 2310] | 0.83 [0.28, 1.61] | 12.3 [11.2, 13.4] | 0.37 [0.20, 0.53] | 1.21 [0.90, 1.56] |
| bba0@1 | 1.423 [1.151, 1.723] | 2235 [2026, 2445] | 3.86 [2.59, 5.17] | 18.0 [16.2, 19.8] | 1.90 [1.43, 2.33] | 1.21 [0.90, 1.56] |
| bola@1 | 1.517 [1.321, 1.753] | 2168 [1959, 2378] | 1.09 [0.27, 2.16] | 22.4 [20.7, 23.9] | 0.30 [0.13, 0.50] | 1.21 [0.90, 1.56] |
| dashjs-dynamic@3 | 1.349 [1.128, 1.613] | 1628 [1413, 1894] | 0.18 [0.00, 0.48] | 7.1 [6.3, 8.1] | 0.13 [0.00, 0.30] | 1.21 [0.90, 1.56] |

Paired QoE difference (same trace instances and seeds):

| Comparison | Mean difference [95% CI] | CI excludes 0? |
|---|---|---|
| throughput@1 − bba-pensieve@1 | -0.270 [-0.439, -0.092] | yes, bba-pensieve@1 higher |
| throughput@1 − robust_mpc@1 | -0.375 [-0.509, -0.252] | yes, robust_mpc@1 higher |
| throughput@1 − bba0@1 | -0.154 [-0.349, +0.040] | no |
| throughput@1 − bola@1 | -0.249 [-0.425, -0.071] | yes, bola@1 higher |
| throughput@1 − dashjs-dynamic@3 | -0.081 [-0.193, +0.022] | no |
| bba-pensieve@1 − robust_mpc@1 | -0.105 [-0.210, +0.003] | no |
| bba-pensieve@1 − bba0@1 | +0.116 [-0.016, +0.245] | no |
| bba-pensieve@1 − bola@1 | +0.021 [-0.065, +0.129] | no |
| bba-pensieve@1 − dashjs-dynamic@3 | +0.189 [+0.037, +0.350] | yes, bba-pensieve@1 higher |
| robust_mpc@1 − bba0@1 | +0.221 [+0.085, +0.364] | yes, robust_mpc@1 higher |
| robust_mpc@1 − bola@1 | +0.126 [+0.007, +0.256] | yes, robust_mpc@1 higher |
| robust_mpc@1 − dashjs-dynamic@3 | +0.295 [+0.161, +0.441] | yes, robust_mpc@1 higher |
| bba0@1 − bola@1 | -0.095 [-0.239, +0.047] | no |
| bba0@1 − dashjs-dynamic@3 | +0.074 [-0.072, +0.221] | no |
| bola@1 − dashjs-dynamic@3 | +0.168 [+0.027, +0.322] | yes, bola@1 higher |

## belgium_4g (n = 40)

| Algorithm | QoE per segment | Average bitrate (kbps) | Stall time (s) | Automatic switches | Stalls | Startup delay (s) |
|---|---|---|---|---|---|---|
| throughput@1 | 1.865 [1.667, 2.053] | 2191 [2025, 2363] | 0.43 [0.00, 1.29] | 9.4 [8.3, 10.6] | 0.10 [0.00, 0.23] | 1.15 [0.95, 1.40] |
| bba-pensieve@1 | 2.071 [1.677, 2.422] | 2869 [2649, 3080] | 2.05 [0.34, 4.94] | 21.4 [18.9, 24.1] | 0.23 [0.07, 0.40] | 1.15 [0.95, 1.40] |
| robust_mpc@1 | 2.355 [1.969, 2.695] | 2862 [2635, 3078] | 2.07 [0.21, 4.95] | 8.7 [7.8, 9.6] | 0.25 [0.10, 0.42] | 1.15 [0.95, 1.40] |
| bba0@1 | 2.251 [1.801, 2.636] | 2914 [2700, 3122] | 3.15 [0.70, 6.71] | 12.3 [10.7, 14.2] | 0.57 [0.28, 0.95] | 1.15 [0.95, 1.40] |
| bola@1 | 2.052 [1.663, 2.398] | 2846 [2627, 3058] | 1.95 [0.27, 4.75] | 21.0 [18.6, 23.3] | 0.17 [0.05, 0.33] | 1.15 [0.95, 1.40] |
| dashjs-dynamic@3 | 2.049 [1.817, 2.291] | 2321 [2101, 2548] | 0.33 [0.00, 0.97] | 6.2 [5.5, 7.0] | 0.15 [0.03, 0.28] | 1.15 [0.95, 1.40] |

Paired QoE difference (same trace instances and seeds):

| Comparison | Mean difference [95% CI] | CI excludes 0? |
|---|---|---|
| throughput@1 − bba-pensieve@1 | -0.206 [-0.438, +0.106] | no |
| throughput@1 − robust_mpc@1 | -0.490 [-0.686, -0.198] | yes, robust_mpc@1 higher |
| throughput@1 − bba0@1 | -0.386 [-0.639, -0.036] | yes, bba0@1 higher |
| throughput@1 − bola@1 | -0.187 [-0.413, +0.119] | no |
| throughput@1 − dashjs-dynamic@3 | -0.184 [-0.290, -0.086] | yes, dashjs-dynamic@3 higher |
| bba-pensieve@1 − robust_mpc@1 | -0.284 [-0.372, -0.194] | yes, robust_mpc@1 higher |
| bba-pensieve@1 − bba0@1 | -0.181 [-0.267, -0.092] | yes, bba0@1 higher |
| bba-pensieve@1 − bola@1 | +0.019 [-0.027, +0.059] | no |
| bba-pensieve@1 − dashjs-dynamic@3 | +0.022 [-0.278, +0.252] | no |
| robust_mpc@1 − bba0@1 | +0.104 [+0.025, +0.205] | yes, robust_mpc@1 higher |
| robust_mpc@1 − bola@1 | +0.303 [+0.212, +0.391] | yes, robust_mpc@1 higher |
| robust_mpc@1 − dashjs-dynamic@3 | +0.306 [+0.009, +0.524] | yes, robust_mpc@1 higher |
| bba0@1 − bola@1 | +0.199 [+0.109, +0.284] | yes, bba0@1 higher |
| bba0@1 − dashjs-dynamic@3 | +0.202 [-0.147, +0.453] | no |
| bola@1 − dashjs-dynamic@3 | +0.003 [-0.297, +0.227] | no |

## QoE weight sensitivity

Rankings under the three QoE variants of the Pensieve paper. Scores are on different
scales, so only ranks are compared. **lin**: bitrate in Mbps, stalls x4.3; **log**: ln(bitrate / lowest), stalls x2.66; **hd**: HD levels weighted heavily, stalls x8.

| Scenario | Best (lin) | Best (log) | Best (hd) | Kendall τ log vs lin | Kendall τ hd vs lin |
|---|---|---|---|---|---|
| step_drop | bba0@1 (≈ bola@1, bba-pensieve@1) | bola@1 (≈ bba-pensieve@1, bba0@1) | bba0@1 | +0.60 | +0.87 |
| oscillation | robust_mpc@1 (≈ bba0@1) | robust_mpc@1 (≈ throughput@1, dashjs-dynamic@3) | robust_mpc@1 (≈ bba0@1, throughput@1, dashjs-dynamic@3) | +0.60 | +0.73 |
| markov | robust_mpc@1 (≈ bba-pensieve@1) | bola@1 (≈ bba-pensieve@1, robust_mpc@1, throughput@1) | bba0@1 (≈ robust_mpc@1, bba-pensieve@1) | +0.20 | +0.60 |
| belgium_4g | robust_mpc@1 | robust_mpc@1 (≈ bba0@1, dashjs-dynamic@3, throughput@1) | robust_mpc@1 (≈ bba0@1) | +0.47 | +1.00 |

Rank of each algorithm (1 = best) under lin / log / hd:

| Algorithm | step_drop | oscillation | markov | belgium_4g |
|---|---|---|---|---|
| throughput@1 | 5 / 4 / 5 | 4 / 2 / 3 | 6 / 4 / 6 | 6 / 4 / 6 |
| bba-pensieve@1 | 3 / 2 / 2 | 6 / 6 / 5 | 2 / 2 / 3 | 3 / 5 / 3 |
| robust_mpc@1 | 4 / 5 / 4 | 1 / 1 / 1 | 1 / 3 / 2 | 1 / 1 / 1 |
| bba0@1 | 1 / 3 / 1 | 2 / 4 / 2 | 4 / 6 / 1 | 2 / 2 / 2 |
| bola@1 | 2 / 1 / 3 | 5 / 5 / 6 | 3 / 1 / 4 | 4 / 6 / 4 |
| dashjs-dynamic@3 | 6 / 6 / 6 | 3 / 3 / 4 | 5 / 5 / 5 | 5 / 3 / 5 |
