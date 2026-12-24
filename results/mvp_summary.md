# MVP results

VOD, chunk-level simulation, every request a CDN hit, HTTP/1.1. 780 runs.
Values are means over n trace instances, with 95% percentile-bootstrap confidence intervals
in brackets. Higher is better for QoE and bitrate; lower for the rest. belgium_4g uses the
Ghent 4G/LTE logs with bandwidth scaled by 0.1 (see data/belgium_4g/README.md).

## step_drop (n = 30)

| Algorithm | QoE per segment | Average bitrate (kbps) | Stall time (s) | Automatic switches | Stalls | Startup delay (s) |
|---|---|---|---|---|---|---|
| throughput@1 | 2.061 [1.843, 2.291] | 2406 [2135, 2677] | 1.42 [0.57, 2.43] | 8.8 [8.2, 9.5] | 0.57 [0.27, 0.93] | 0.59 [0.57, 0.61] |
| bba-pensieve@1 | 2.395 [2.136, 2.648] | 3029 [2838, 3212] | 1.99 [0.79, 3.37] | 17.1 [14.4, 19.9] | 0.37 [0.20, 0.53] | 0.59 [0.57, 0.61] |
| robust_mpc@1 | 2.228 [2.004, 2.431] | 2746 [2609, 2882] | 2.43 [1.11, 3.99] | 9.3 [8.7, 9.9] | 0.53 [0.33, 0.73] | 0.59 [0.57, 0.61] |
| bba0@1 | 2.387 [2.159, 2.613] | 3109 [2920, 3287] | 4.40 [2.89, 6.13] | 12.1 [10.8, 13.4] | 1.00 [0.73, 1.33] | 0.59 [0.57, 0.61] |
| bola@1 | 2.490 [2.254, 2.718] | 2962 [2770, 3142] | 0.40 [0.09, 0.78] | 17.5 [14.9, 20.2] | 0.20 [0.07, 0.37] | 0.59 [0.57, 0.61] |
| dashjs-dynamic@3 | 1.862 [1.680, 2.050] | 2147 [1953, 2345] | 0.00 [0.00, 0.00] | 7.4 [6.7, 8.0] | 0.00 [0.00, 0.00] | 0.59 [0.57, 0.61] |

Paired QoE difference (same trace instances and seeds):

| Comparison | Mean difference [95% CI] | CI excludes 0? |
|---|---|---|
| throughput@1 − bba-pensieve@1 | -0.334 [-0.469, -0.193] | yes, bba-pensieve@1 higher |
| throughput@1 − robust_mpc@1 | -0.167 [-0.282, -0.040] | yes, robust_mpc@1 higher |
| throughput@1 − bba0@1 | -0.325 [-0.449, -0.189] | yes, bba0@1 higher |
| throughput@1 − bola@1 | -0.429 [-0.538, -0.323] | yes, bola@1 higher |
| throughput@1 − dashjs-dynamic@3 | +0.199 [+0.100, +0.302] | yes, throughput@1 higher |
| bba-pensieve@1 − robust_mpc@1 | +0.167 [+0.006, +0.322] | yes, bba-pensieve@1 higher |
| bba-pensieve@1 − bba0@1 | +0.009 [-0.113, +0.146] | no |
| bba-pensieve@1 − bola@1 | -0.095 [-0.193, -0.012] | yes, bola@1 higher |
| bba-pensieve@1 − dashjs-dynamic@3 | +0.533 [+0.359, +0.702] | yes, bba-pensieve@1 higher |
| robust_mpc@1 − bba0@1 | -0.159 [-0.304, -0.006] | yes, bba0@1 higher |
| robust_mpc@1 − bola@1 | -0.262 [-0.385, -0.138] | yes, bola@1 higher |
| robust_mpc@1 − dashjs-dynamic@3 | +0.366 [+0.225, +0.493] | yes, robust_mpc@1 higher |
| bba0@1 − bola@1 | -0.104 [-0.232, +0.016] | no |
| bba0@1 − dashjs-dynamic@3 | +0.524 [+0.376, +0.683] | yes, bba0@1 higher |
| bola@1 − dashjs-dynamic@3 | +0.628 [+0.489, +0.774] | yes, bola@1 higher |

## oscillation (n = 30)

| Algorithm | QoE per segment | Average bitrate (kbps) | Stall time (s) | Automatic switches | Stalls | Startup delay (s) |
|---|---|---|---|---|---|---|
| throughput@1 | 1.591 [1.505, 1.670] | 1872 [1784, 1959] | 0.00 [0.00, 0.00] | 13.0 [11.2, 14.8] | 0.00 [0.00, 0.00] | 0.62 [0.60, 0.64] |
| bba-pensieve@1 | 1.305 [1.199, 1.416] | 2285 [2183, 2393] | 0.07 [0.00, 0.18] | 33.9 [32.4, 35.3] | 0.07 [0.00, 0.17] | 0.62 [0.60, 0.64] |
| robust_mpc@1 | 1.738 [1.640, 1.837] | 2235 [2141, 2335] | 0.08 [0.00, 0.24] | 13.7 [12.0, 15.3] | 0.07 [0.00, 0.17] | 0.62 [0.60, 0.64] |
| bba0@1 | 1.652 [1.539, 1.767] | 2317 [2213, 2429] | 0.41 [0.06, 0.93] | 22.8 [21.0, 24.5] | 0.40 [0.10, 0.80] | 0.62 [0.60, 0.64] |
| bola@1 | 1.312 [1.205, 1.430] | 2268 [2165, 2377] | 0.00 [0.00, 0.01] | 34.0 [32.4, 35.5] | 0.03 [0.00, 0.10] | 0.62 [0.60, 0.64] |
| dashjs-dynamic@3 | 1.682 [1.593, 1.780] | 1924 [1827, 2030] | 0.22 [0.10, 0.36] | 7.0 [6.3, 7.7] | 0.37 [0.17, 0.57] | 0.62 [0.60, 0.64] |

Paired QoE difference (same trace instances and seeds):

| Comparison | Mean difference [95% CI] | CI excludes 0? |
|---|---|---|
| throughput@1 − bba-pensieve@1 | +0.286 [+0.202, +0.366] | yes, throughput@1 higher |
| throughput@1 − robust_mpc@1 | -0.147 [-0.238, -0.053] | yes, robust_mpc@1 higher |
| throughput@1 − bba0@1 | -0.061 [-0.145, +0.026] | no |
| throughput@1 − bola@1 | +0.279 [+0.204, +0.352] | yes, throughput@1 higher |
| throughput@1 − dashjs-dynamic@3 | -0.091 [-0.164, -0.021] | yes, dashjs-dynamic@3 higher |
| bba-pensieve@1 − robust_mpc@1 | -0.434 [-0.537, -0.330] | yes, robust_mpc@1 higher |
| bba-pensieve@1 − bba0@1 | -0.347 [-0.446, -0.245] | yes, bba0@1 higher |
| bba-pensieve@1 − bola@1 | -0.007 [-0.053, +0.038] | no |
| bba-pensieve@1 − dashjs-dynamic@3 | -0.378 [-0.461, -0.298] | yes, dashjs-dynamic@3 higher |
| robust_mpc@1 − bba0@1 | +0.086 [+0.026, +0.150] | yes, robust_mpc@1 higher |
| robust_mpc@1 − bola@1 | +0.426 [+0.314, +0.538] | yes, robust_mpc@1 higher |
| robust_mpc@1 − dashjs-dynamic@3 | +0.056 [-0.034, +0.150] | no |
| bba0@1 − bola@1 | +0.340 [+0.224, +0.454] | yes, bba0@1 higher |
| bba0@1 − dashjs-dynamic@3 | -0.031 [-0.115, +0.060] | no |
| bola@1 − dashjs-dynamic@3 | -0.370 [-0.454, -0.285] | yes, dashjs-dynamic@3 higher |

## markov (n = 30)

| Algorithm | QoE per segment | Average bitrate (kbps) | Stall time (s) | Automatic switches | Stalls | Startup delay (s) |
|---|---|---|---|---|---|---|
| throughput@1 | 1.246 [1.076, 1.437] | 1530 [1376, 1693] | 0.33 [0.00, 0.83] | 9.7 [8.9, 10.6] | 0.17 [0.03, 0.33] | 1.27 [0.96, 1.61] |
| bba-pensieve@1 | 1.412 [1.197, 1.641] | 2130 [1926, 2335] | 1.20 [0.43, 2.11] | 24.9 [23.1, 26.6] | 0.50 [0.27, 0.73] | 1.27 [0.96, 1.61] |
| robust_mpc@1 | 1.575 [1.373, 1.800] | 2056 [1845, 2269] | 1.13 [0.37, 2.08] | 11.4 [10.5, 12.5] | 0.47 [0.23, 0.70] | 1.27 [0.96, 1.61] |
| bba0@1 | 1.214 [0.929, 1.525] | 2195 [1992, 2402] | 5.59 [4.13, 7.13] | 18.7 [16.9, 20.5] | 1.90 [1.43, 2.37] | 1.27 [0.96, 1.61] |
| bola@1 | 1.490 [1.292, 1.715] | 2118 [1913, 2324] | 0.81 [0.29, 1.42] | 22.6 [21.1, 23.9] | 0.27 [0.10, 0.47] | 1.27 [0.96, 1.61] |
| dashjs-dynamic@3 | 1.325 [1.112, 1.578] | 1580 [1369, 1825] | 0.08 [0.00, 0.22] | 6.7 [6.0, 7.6] | 0.10 [0.00, 0.20] | 1.27 [0.96, 1.61] |

Paired QoE difference (same trace instances and seeds):

| Comparison | Mean difference [95% CI] | CI excludes 0? |
|---|---|---|
| throughput@1 − bba-pensieve@1 | -0.166 [-0.328, -0.012] | yes, bba-pensieve@1 higher |
| throughput@1 − robust_mpc@1 | -0.329 [-0.475, -0.189] | yes, robust_mpc@1 higher |
| throughput@1 − bba0@1 | +0.032 [-0.207, +0.273] | no |
| throughput@1 − bola@1 | -0.244 [-0.399, -0.089] | yes, bola@1 higher |
| throughput@1 − dashjs-dynamic@3 | -0.078 [-0.184, +0.021] | no |
| bba-pensieve@1 − robust_mpc@1 | -0.163 [-0.245, -0.078] | yes, robust_mpc@1 higher |
| bba-pensieve@1 − bba0@1 | +0.198 [+0.057, +0.347] | yes, bba-pensieve@1 higher |
| bba-pensieve@1 − bola@1 | -0.078 [-0.157, -0.003] | yes, bola@1 higher |
| bba-pensieve@1 − dashjs-dynamic@3 | +0.088 [-0.033, +0.221] | no |
| robust_mpc@1 − bba0@1 | +0.361 [+0.224, +0.517] | yes, robust_mpc@1 higher |
| robust_mpc@1 − bola@1 | +0.085 [+0.005, +0.164] | yes, robust_mpc@1 higher |
| robust_mpc@1 − dashjs-dynamic@3 | +0.250 [+0.129, +0.385] | yes, robust_mpc@1 higher |
| bba0@1 − bola@1 | -0.276 [-0.425, -0.138] | yes, bola@1 higher |
| bba0@1 − dashjs-dynamic@3 | -0.111 [-0.299, +0.085] | no |
| bola@1 − dashjs-dynamic@3 | +0.166 [+0.032, +0.306] | yes, bola@1 higher |

## belgium_4g (n = 40)

| Algorithm | QoE per segment | Average bitrate (kbps) | Stall time (s) | Automatic switches | Stalls | Startup delay (s) |
|---|---|---|---|---|---|---|
| throughput@1 | 1.809 [1.598, 2.003] | 2127 [1968, 2293] | 0.52 [0.00, 1.52] | 8.9 [7.9, 9.9] | 0.10 [0.00, 0.23] | 1.23 [1.00, 1.52] |
| bba-pensieve@1 | 1.912 [1.419, 2.314] | 2814 [2595, 3026] | 2.82 [0.42, 7.09] | 22.4 [19.9, 24.6] | 0.23 [0.05, 0.45] | 1.23 [1.00, 1.52] |
| robust_mpc@1 | 2.197 [1.704, 2.592] | 2799 [2571, 3020] | 2.92 [0.44, 7.31] | 9.2 [8.2, 10.3] | 0.35 [0.17, 0.55] | 1.23 [1.00, 1.52] |
| bba0@1 | 2.076 [1.531, 2.538] | 2850 [2636, 3059] | 4.23 [0.95, 9.11] | 12.6 [10.9, 14.3] | 0.53 [0.25, 0.85] | 1.23 [1.00, 1.52] |
| bola@1 | 1.944 [1.551, 2.296] | 2780 [2563, 2991] | 2.16 [0.33, 5.07] | 22.4 [20.3, 24.6] | 0.30 [0.07, 0.57] | 1.23 [1.00, 1.52] |
| dashjs-dynamic@3 | 1.909 [1.668, 2.154] | 2195 [1976, 2422] | 0.42 [0.01, 1.19] | 6.3 [5.6, 7.0] | 0.15 [0.03, 0.28] | 1.23 [1.00, 1.52] |

Paired QoE difference (same trace instances and seeds):

| Comparison | Mean difference [95% CI] | CI excludes 0? |
|---|---|---|
| throughput@1 − bba-pensieve@1 | -0.103 [-0.382, +0.322] | no |
| throughput@1 − robust_mpc@1 | -0.388 [-0.649, +0.028] | no |
| throughput@1 − bba0@1 | -0.267 [-0.586, +0.200] | no |
| throughput@1 − bola@1 | -0.135 [-0.361, +0.167] | no |
| throughput@1 − dashjs-dynamic@3 | -0.100 [-0.211, +0.005] | no |
| bba-pensieve@1 − robust_mpc@1 | -0.285 [-0.368, -0.199] | yes, robust_mpc@1 higher |
| bba-pensieve@1 − bba0@1 | -0.164 [-0.263, -0.046] | yes, bba0@1 higher |
| bba-pensieve@1 − bola@1 | -0.031 [-0.165, +0.056] | no |
| bba-pensieve@1 − dashjs-dynamic@3 | +0.003 [-0.435, +0.291] | no |
| robust_mpc@1 − bba0@1 | +0.121 [+0.023, +0.244] | yes, robust_mpc@1 higher |
| robust_mpc@1 − bola@1 | +0.254 [+0.101, +0.363] | yes, robust_mpc@1 higher |
| robust_mpc@1 − dashjs-dynamic@3 | +0.288 [-0.148, +0.571] | no |
| bba0@1 − bola@1 | +0.133 [-0.048, +0.268] | no |
| bba0@1 − dashjs-dynamic@3 | +0.167 [-0.302, +0.492] | no |
| bola@1 − dashjs-dynamic@3 | +0.034 [-0.275, +0.264] | no |

## QoE weight sensitivity

Rankings under the three QoE variants of the Pensieve paper. Scores are on different
scales, so only ranks are compared. **lin**: bitrate in Mbps, stalls x4.3; **log**: ln(bitrate / lowest), stalls x2.66; **hd**: HD levels weighted heavily, stalls x8.

| Scenario | Best (lin) | Best (log) | Best (hd) | Kendall τ log vs lin | Kendall τ hd vs lin |
|---|---|---|---|---|---|
| step_drop | bola@1 (≈ bba0@1) | bola@1 | bba0@1 | +0.87 | +0.73 |
| oscillation | robust_mpc@1 (≈ dashjs-dynamic@3) | robust_mpc@1 (≈ throughput@1, dashjs-dynamic@3) | robust_mpc@1 (≈ dashjs-dynamic@3, bba0@1, throughput@1) | +0.73 | +1.00 |
| markov | robust_mpc@1 | bola@1 (≈ robust_mpc@1, throughput@1, dashjs-dynamic@3) | robust_mpc@1 (≈ bba0@1, bola@1) | +0.73 | +0.47 |
| belgium_4g | robust_mpc@1 (≈ dashjs-dynamic@3, throughput@1) | robust_mpc@1 (≈ throughput@1, bba0@1, bola@1, dashjs-dynamic@3) | robust_mpc@1 (≈ bba0@1) | +0.33 | +0.87 |

Rank of each algorithm (1 = best) under lin / log / hd:

| Algorithm | step_drop | oscillation | markov | belgium_4g |
|---|---|---|---|---|
| throughput@1 | 5 / 4 / 5 | 4 / 2 / 4 | 5 / 4 / 6 | 6 / 2 / 6 |
| bba-pensieve@1 | 2 / 2 / 3 | 6 / 6 / 6 | 3 / 3 / 4 | 4 / 6 / 3 |
| robust_mpc@1 | 4 / 5 / 4 | 1 / 1 / 1 | 1 / 2 / 1 | 1 / 1 / 1 |
| bba0@1 | 3 / 3 / 1 | 3 / 4 / 3 | 6 / 6 / 2 | 2 / 3 / 2 |
| bola@1 | 1 / 1 / 2 | 5 / 5 / 5 | 2 / 1 / 3 | 3 / 4 / 4 |
| dashjs-dynamic@3 | 6 / 6 / 6 | 2 / 3 / 2 | 4 / 5 / 5 | 5 / 5 / 5 |
