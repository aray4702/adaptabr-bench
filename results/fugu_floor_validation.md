# Fugu-lite prediction floor on validation instances

1832 validation instances (every test-matrix case with validation seeds; test seeds 0-2 unused). Score = mean QoE averaged over the three modes. Rule fixed in advance: highest score; within 0.01 of the best, the smallest fraction.

| Floor | Score | VOD | Live | Low-latency | VOD seen | VOD unseen | LL seen | LL unseen | GEO VOD stall (s) |
|---|---|---|---|---|---|---|---|---|---|
| none | -1.360 | -1.210 | -1.565 | -1.306 | +0.924 | -2.606 | -0.315 | -1.968 | 74.0 |
| 0.5 | +0.496 | +0.723 | +0.867 | -0.101 | +1.016 | +0.532 | -0.120 | -0.088 | 42.4 |
| 0.6 | +0.685 | +0.896 | +1.138 | +0.021 | +1.063 | +0.786 | +0.062 | -0.007 | 22.2 |
| 0.7 | +0.845 | +0.997 | +1.197 | +0.341 | +1.127 | +0.912 | +0.354 | +0.333 | 17.3 |
| 0.8 | +0.991 | +1.106 | +1.431 | +0.435 | +1.183 | +1.055 | +0.482 | +0.404 | 4.8 |
| 0.9 **chosen** | +1.053 | +1.165 | +1.478 | +0.517 | +1.226 | +1.125 | +0.494 | +0.533 | 0.5 |
| 1.0 | +1.053 | +1.209 | +1.486 | +0.465 | +1.291 | +1.156 | +0.436 | +0.484 | 0.0 |
| robust_mpc | +0.827 | +1.261 | +1.468 | -0.248 | +1.357 | +1.197 | -0.163 | -0.305 | 0.0 |

Chosen fraction: 0.9.
