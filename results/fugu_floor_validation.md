# Fugu-lite prediction floor on validation instances

1920 validation instances (every test-matrix case with validation seeds; test seeds 0-2 unused). Score = mean QoE averaged over the three modes. Rule fixed in advance: highest score; within 0.01 of the best, the smallest fraction.

| Floor | Score | VOD | Live | Low-latency | VOD seen | VOD unseen | LL seen | LL unseen | GEO VOD stall (s) |
|---|---|---|---|---|---|---|---|---|---|
| none | -0.410 | -0.317 | -0.297 | -0.615 | +0.924 | -1.129 | -0.309 | -0.787 | 74.0 |
| 0.5 | +0.415 | +0.635 | +0.754 | -0.143 | +1.016 | +0.385 | -0.119 | -0.156 | 42.4 |
| 0.6 | +0.663 | +0.869 | +1.119 | +0.000 | +1.063 | +0.743 | +0.058 | -0.032 | 22.2 |
| 0.7 | +0.855 | +1.021 | +1.207 | +0.339 | +1.127 | +0.951 | +0.345 | +0.335 | 17.3 |
| 0.8 | +1.006 | +1.150 | +1.449 | +0.417 | +1.183 | +1.129 | +0.472 | +0.386 | 4.8 |
| 0.9 **chosen** | +1.073 | +1.216 | +1.506 | +0.498 | +1.226 | +1.209 | +0.482 | +0.507 | 0.5 |
| 1.0 | +1.079 | +1.266 | +1.521 | +0.449 | +1.291 | +1.250 | +0.423 | +0.463 | 0.0 |
| robust_mpc | +0.862 | +1.320 | +1.505 | -0.238 | +1.357 | +1.296 | -0.157 | -0.283 | 0.0 |

Chosen fraction: 0.9.
