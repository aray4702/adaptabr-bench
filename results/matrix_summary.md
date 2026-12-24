# Test matrix results

Chunk-level simulation, sim 0.3.0. 30228 runs: 2748 instances (3 seeds per case) × 11 algorithms.

Rankings are the mean rank of each algorithm within each instance (1 = best of 11, by QoE), so every scenario counts equally whatever its QoE scale. QoE is never compared across playback modes. Bold is the best in each column.

Runs per part and mode:

| Part | VOD | Live | Low-latency live |
|---|---|---|---|
| core | 3960 | 3168 | 2376 |
| cdn | 2112 | 2640 | 2904 |
| protocol | 4356 | 4356 | 4356 |

## Overall ranking (core part: every behaviour × network, default CDN and protocol)

Among all 11 algorithms:

| Algorithm | VOD (mean rank) | Live (mean rank) | Low-latency live (mean rank) |
|---|---|---|---|
| throughput@1 | 8.2 | 6.6 | 5.8 |
| bba-pensieve@1 | 4.7 | 7.0 | 8.4 |
| robust_mpc@1 | **2.6** | **2.9** | 7.0 |
| bba0@1 | 3.1 | 4.5 | 8.4 |
| bola@1 | 5.4 | 7.9 | 8.4 |
| dashjs-dynamic@3 | 8.0 | 6.2 | 2.6 |
| hlsjs@2 | 8.7 | 8.0 | 4.3 |
| shaka@2 | 9.5 | 7.8 | 5.0 |
| exoplayer@1 | 8.5 | 8.5 | 9.3 |
| fugu_lite@2 | 3.2 | 3.0 | 4.8 |
| pensieve@1 | 4.1 | 3.6 | **2.0** |

Among the 9 hand-designed algorithms only (learned ones left out, as in phase 2):

| Algorithm | VOD (mean rank) | Live (mean rank) | Low-latency live (mean rank) |
|---|---|---|---|
| throughput@1 | 6.4 | 5.0 | 4.1 |
| bba-pensieve@1 | 3.3 | 5.4 | 6.6 |
| robust_mpc@1 | **1.9** | **1.8** | 5.2 |
| bba0@1 | 2.1 | 3.1 | 6.6 |
| bola@1 | 3.9 | 6.2 | 6.6 |
| dashjs-dynamic@3 | 6.3 | 4.6 | **1.8** |
| hlsjs@2 | 6.8 | 6.2 | 2.8 |
| shaka@2 | 7.7 | 6.1 | 3.5 |
| exoplayer@1 | 6.6 | 6.7 | 7.5 |

Mean QoE per segment (not comparable across modes):

| Algorithm | VOD | Live | Low-latency live |
|---|---|---|---|
| throughput@1 | 0.402 | 1.037 | -0.449 |
| bba-pensieve@1 | 1.221 | 0.983 | -0.503 |
| robust_mpc@1 | 1.455 | 1.547 | -0.488 |
| bba0@1 | 1.388 | 1.264 | -0.503 |
| bola@1 | 1.167 | 0.850 | -0.503 |
| dashjs-dynamic@3 | 0.449 | 1.119 | 0.543 |
| hlsjs@2 | 0.437 | 0.866 | -0.274 |
| shaka@2 | 0.288 | 0.985 | -0.224 |
| exoplayer@1 | 0.539 | 0.857 | -0.506 |
| fugu_lite@2 | 1.215 | 1.237 | -0.256 |
| pensieve@1 | 1.112 | 1.426 | 0.728 |

## VOD: mean rank by network category

| Algorithm | dynamic | congestion | outage | loss | reorder | rtt | long_rtt | handover | combined |
|---|---|---|---|---|---|---|---|---|---|
| throughput@1 | 8.7 | 8.7 | 8.3 | 7.9 | 8.8 | 8.3 | 8.1 | 7.8 | 5.1 |
| bba-pensieve@1 | 4.5 | 5.1 | 5.3 | 5.0 | 4.6 | 5.3 | 4.6 | 3.7 | 6.1 |
| robust_mpc@1 | 3.2 | 3.0 | **2.5** | **1.9** | **1.5** | 2.5 | **1.9** | 2.6 | **4.6** |
| bba0@1 | 3.1 | 3.2 | 3.2 | 2.7 | 4.2 | 3.1 | 2.4 | **2.4** | 6.3 |
| bola@1 | 5.0 | 5.7 | 5.8 | 5.6 | 4.7 | 5.9 | 5.5 | 4.9 | 6.3 |
| dashjs-dynamic@3 | 7.7 | 7.6 | 8.2 | 9.1 | 7.7 | 8.0 | 8.4 | 8.2 | 5.1 |
| hlsjs@2 | 9.3 | 9.2 | 8.6 | 8.3 | 8.2 | 9.0 | 8.0 | 9.1 | 5.1 |
| shaka@2 | 9.6 | 9.8 | 9.9 | 9.9 | 8.9 | 8.9 | 9.5 | 9.0 | 10.0 |
| exoplayer@1 | 8.2 | 8.9 | 8.2 | 9.1 | 9.1 | 9.9 | 8.5 | 8.2 | 5.1 |
| fugu_lite@2 | **3.0** | **1.7** | 2.6 | 2.8 | 4.7 | **1.1** | 5.2 | 3.7 | 5.8 |
| pensieve@1 | 3.7 | 3.1 | 3.4 | 3.6 | 3.7 | 4.0 | 3.8 | 6.3 | 6.6 |

## VOD: mean rank by user behaviour

| Algorithm | continuous | occasional_seek | repeated_seek | long_pause | short_video_swipe |
|---|---|---|---|---|---|
| throughput@1 | 7.1 | 7.7 | 8.9 | 8.0 | 9.4 |
| bba-pensieve@1 | 5.8 | 4.8 | 4.8 | 3.5 | 4.8 |
| robust_mpc@1 | **2.6** | **2.8** | **2.1** | 3.4 | **2.2** |
| bba0@1 | 3.3 | 2.9 | 3.0 | **2.4** | 3.9 |
| bola@1 | 6.2 | 5.5 | 5.5 | 4.4 | 5.5 |
| dashjs-dynamic@3 | 6.2 | 8.7 | 8.5 | 6.9 | 9.7 |
| hlsjs@2 | 9.0 | 8.6 | 8.9 | 9.5 | 7.4 |
| shaka@2 | 9.3 | 9.5 | 9.8 | 9.3 | 9.9 |
| exoplayer@1 | 8.7 | 8.9 | 7.9 | 9.1 | 7.6 |
| fugu_lite@2 | 3.7 | 3.5 | 2.7 | 3.3 | 2.8 |
| pensieve@1 | 4.2 | 3.2 | 4.0 | 6.3 | 2.7 |

## Live: mean rank by network category

| Algorithm | dynamic | congestion | outage | loss | reorder | rtt | long_rtt | handover | combined |
|---|---|---|---|---|---|---|---|---|---|
| throughput@1 | 7.1 | 7.3 | 6.6 | 6.3 | 9.0 | 6.7 | 7.2 | 4.6 | **4.9** |
| bba-pensieve@1 | 6.8 | 7.5 | 6.2 | 6.7 | 5.8 | 8.6 | 6.6 | 8.0 | 6.1 |
| robust_mpc@1 | 3.5 | 3.1 | 3.2 | **2.0** | **1.6** | 2.7 | 2.8 | **2.1** | **4.9** |
| bba0@1 | 4.2 | 4.4 | 4.6 | 3.9 | 4.1 | 5.2 | 3.8 | 5.5 | 6.5 |
| bola@1 | 7.6 | 8.6 | 7.3 | 7.6 | 7.4 | 9.4 | 7.9 | 8.9 | 6.6 |
| dashjs-dynamic@3 | 5.8 | 6.2 | 7.2 | 7.6 | 6.2 | 5.4 | 6.3 | 5.3 | **4.9** |
| hlsjs@2 | 8.7 | 8.1 | 9.0 | 7.2 | 5.4 | 8.0 | 7.8 | 8.2 | **4.9** |
| shaka@2 | 8.1 | 8.8 | 8.2 | 9.1 | 8.0 | 6.7 | 7.5 | 5.3 | 9.8 |
| exoplayer@1 | 8.1 | 8.6 | 8.9 | 9.3 | 10.2 | 9.6 | 8.1 | 8.3 | **4.9** |
| fugu_lite@2 | **3.0** | **1.4** | **2.4** | 2.2 | 2.4 | **1.1** | 5.4 | 3.7 | 5.9 |
| pensieve@1 | 3.1 | 2.0 | 2.4 | 4.1 | 5.9 | 2.6 | **2.6** | 6.1 | 6.8 |

## Live: mean rank by user behaviour

| Algorithm | continuous | pause_behind_edge | dvr_seek_back | channel_switch |
|---|---|---|---|---|
| throughput@1 | 5.1 | 7.0 | 6.9 | 7.4 |
| bba-pensieve@1 | 8.9 | 5.9 | 6.7 | 6.4 |
| robust_mpc@1 | 3.5 | **2.6** | **2.5** | 2.9 |
| bba0@1 | 6.3 | 4.1 | 3.6 | 4.1 |
| bola@1 | 9.8 | 7.1 | 7.2 | 7.7 |
| dashjs-dynamic@3 | 4.9 | 5.8 | 5.8 | 8.4 |
| hlsjs@2 | 6.6 | 8.9 | 8.5 | 7.9 |
| shaka@2 | 6.0 | 8.3 | 8.4 | 8.5 |
| exoplayer@1 | 8.1 | 9.4 | 9.0 | 7.4 |
| fugu_lite@2 | **3.3** | 2.8 | 3.2 | 2.8 |
| pensieve@1 | **3.3** | 4.4 | 4.2 | **2.4** |

## Low-latency live: mean rank by network category

| Algorithm | dynamic | congestion | outage | loss | reorder | rtt | long_rtt | handover | combined |
|---|---|---|---|---|---|---|---|---|---|
| throughput@1 | 5.3 | 5.9 | 5.9 | 5.7 | 5.0 | 6.8 | 6.7 | 5.7 | **5.2** |
| bba-pensieve@1 | 8.1 | 9.1 | 9.1 | 9.0 | 8.3 | 8.5 | 7.5 | 9.2 | **5.2** |
| robust_mpc@1 | 7.0 | 6.9 | 6.7 | 7.5 | 7.6 | 7.7 | 6.8 | 6.7 | **5.2** |
| bba0@1 | 8.1 | 9.1 | 9.1 | 9.0 | 8.3 | 8.5 | 7.5 | 9.2 | **5.2** |
| bola@1 | 8.1 | 9.1 | 9.1 | 9.0 | 8.3 | 8.5 | 7.5 | 9.2 | **5.2** |
| dashjs-dynamic@3 | 2.5 | 2.5 | 1.9 | **1.5** | 3.8 | 2.0 | 4.7 | **2.0** | **5.2** |
| hlsjs@2 | 4.2 | 4.6 | 4.6 | 4.5 | 4.2 | 3.6 | 3.7 | 4.6 | **5.2** |
| shaka@2 | 5.6 | 3.2 | 3.9 | 3.3 | 5.1 | 6.0 | 6.5 | 4.0 | 9.5 |
| exoplayer@1 | 9.0 | 10.4 | 10.4 | 9.9 | 9.8 | 9.6 | 8.0 | 9.7 | **5.2** |
| fugu_lite@2 | 6.4 | 4.0 | 3.7 | 4.7 | 4.6 | 3.7 | 5.9 | 3.3 | **5.2** |
| pensieve@1 | **1.9** | **1.1** | **1.8** | 2.0 | **1.1** | **1.2** | **1.1** | 2.3 | 9.5 |

## Low-latency live: mean rank by user behaviour

| Algorithm | continuous | short_pause_catch_up | channel_switch |
|---|---|---|---|
| throughput@1 | 5.8 | 5.9 | 5.7 |
| bba-pensieve@1 | 8.4 | 8.4 | 8.3 |
| robust_mpc@1 | 7.0 | 7.0 | 6.9 |
| bba0@1 | 8.4 | 8.4 | 8.3 |
| bola@1 | 8.4 | 8.4 | 8.3 |
| dashjs-dynamic@3 | 2.5 | 2.4 | 2.9 |
| hlsjs@2 | 4.3 | 4.4 | 4.3 |
| shaka@2 | 5.0 | 4.9 | 5.0 |
| exoplayer@1 | 9.3 | 9.4 | 9.2 |
| fugu_lite@2 | 5.0 | 4.8 | 4.8 |
| pensieve@1 | **1.8** | **2.0** | **2.2** |

## Behaviour metrics (core part, means over networks and seeds)

| Metric | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@3 | hlsjs@2 | shaka@2 | exoplayer@1 | fugu_lite@2 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| VOD seek latency (s), occasional seeks | 3.81 | 1.06 | 1.15 | 1.06 | 1.06 | 3.48 | 3.24 | 3.64 | 3.05 | 1.29 | 1.10 |
| VOD seek latency (s), repeated seeks | 3.88 | 0.92 | 0.93 | 0.92 | 0.92 | 3.34 | 2.74 | 3.48 | 2.84 | 1.09 | 0.92 |
| VOD startup per short video (s) | 2.95 | 0.82 | 0.85 | 0.82 | 0.82 | 2.92 | 2.12 | 2.83 | 2.29 | 0.99 | 0.85 |
| VOD stall time (s), long pause | 0.39 | 1.49 | 0.42 | 2.04 | 2.42 | 0.39 | 0.24 | 0.31 | 0.17 | 3.75 | 7.83 |
| Live latency, mean (s) | 16.32 | 15.19 | 15.98 | 15.56 | 15.18 | 15.51 | 15.50 | 16.47 | 15.66 | 17.73 | 15.93 |
| Live latency, p95 (s) | 17.41 | 15.72 | 16.91 | 16.23 | 15.70 | 16.15 | 16.12 | 17.18 | 16.39 | 20.58 | 16.89 |
| Live DVR seek latency (s) | 4.11 | 1.04 | 1.04 | 1.04 | 1.04 | 3.71 | 3.02 | 3.74 | 3.18 | 1.40 | 1.14 |
| Live channel-switch startup (s) | 2.98 | 0.85 | 0.85 | 0.85 | 0.85 | 2.75 | 2.22 | 2.96 | 2.24 | 1.13 | 0.89 |
| LL latency error |lat − 3 s| (s) | 0.28 | 0.28 | 0.28 | 0.28 | 0.28 | 0.48 | 0.28 | 0.40 | 0.28 | 0.52 | 0.41 |
| LL mean |playback rate − 1| | 0.013 | 0.013 | 0.013 | 0.013 | 0.013 | 0.024 | 0.013 | 0.019 | 0.013 | 0.024 | 0.026 |
| LL jumps to live edge after a pause | 1.71 | 1.71 | 1.71 | 1.71 | 1.71 | 1.93 | 1.71 | 1.96 | 1.71 | 2.54 | 1.78 |
| LL channel-switch startup (s) | 0.39 | 0.39 | 0.39 | 0.39 | 0.39 | 0.66 | 0.44 | 0.52 | 0.39 | 0.58 | 0.62 |

## CDN conditions: QoE change against all hits (paired)

### VOD

| cdn | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@3 | hlsjs@2 | shaka@2 | exoplayer@1 | fugu_lite@2 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| low_hit_rate | -0.055 [-0.084, -0.024] | -0.038 | -0.068 | -0.111 | -0.100 | -0.053 | -0.116 | +0.030 | +0.023 | -0.065 | -0.508 | -0.072 |
| cold_cache | -0.057 [-0.082, -0.032] | -0.076 | -0.054 | -0.074 | -0.053 | -0.054 | -0.071 | -0.054 | -0.016 | -0.060 | -0.315 | -0.100 |
| top_quality_cold | -0.056 [-0.082, -0.034] | -0.133 | -0.033 | -0.023 | -0.051 | -0.040 | -0.118 | -0.009 | -0.066 | -0.026 | -0.435 | -0.037 |
| tiered_shield | -0.026 [-0.050, -0.005] | -0.073 | -0.041 | -0.027 | -0.022 | -0.028 | -0.035 | -0.008 | +0.001 | -0.005 | -0.092 | -0.019 |
| slow_origin | -0.322 [-0.362, -0.281] | -0.381 | -0.308 | -0.369 | -0.299 | -0.321 | -0.373 | -0.254 | -0.249 | -0.343 | -3.802 | -0.423 |
| overloaded_edge | -0.365 [-0.408, -0.323] | -0.419 | -0.276 | -0.344 | -0.359 | -0.253 | -0.392 | -0.491 | -0.360 | -0.394 | -0.556 | -0.375 |
| node_failure | -0.071 [-0.088, -0.052] | +0.007 | -0.070 | -0.090 | -0.103 | -0.086 | -0.143 | -0.014 | -0.060 | -0.080 | -0.983 | -0.097 |
| errors_5xx | -0.014 [-0.037, +0.003] | -0.098 | -0.003 | +0.002 | -0.010 | -0.008 | +0.001 | -0.009 | -0.006 | +0.003 | -0.193 | -0.007 |

### Live

| cdn | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@3 | hlsjs@2 | shaka@2 | exoplayer@1 | fugu_lite@2 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| low_hit_rate | -0.034 [-0.046, -0.022] | -0.052 | +0.025 | -0.106 | -0.030 | -0.030 | -0.056 | -0.011 | -0.017 | -0.031 | -1.027 | -0.036 |
| cold_cache | -0.013 [-0.026, -0.000] | -0.013 | +0.040 | -0.041 | -0.005 | -0.017 | -0.032 | -0.001 | -0.032 | -0.016 | -0.518 | -0.032 |
| top_quality_cold | -0.020 [-0.027, -0.014] | -0.052 | -0.002 | -0.015 | -0.011 | +0.001 | -0.025 | -0.016 | -0.039 | -0.020 | -0.738 | -0.008 |
| tiered_shield | -0.016 [-0.022, -0.010] | -0.025 | -0.008 | -0.024 | -0.016 | -0.006 | -0.008 | -0.012 | -0.028 | -0.015 | -0.057 | -0.026 |
| slow_origin | -0.207 [-0.238, -0.177] | -0.356 | -0.009 | -0.295 | -0.071 | -0.042 | -0.262 | -0.215 | -0.278 | -0.336 | -4.169 | -0.378 |
| overloaded_edge | -0.224 [-0.250, -0.200] | -0.367 | -0.048 | -0.339 | -0.158 | -0.033 | -0.239 | -0.303 | -0.280 | -0.250 | -0.801 | -0.377 |
| node_failure | -0.039 [-0.049, -0.028] | -0.044 | -0.011 | -0.058 | -0.023 | -0.011 | -0.034 | -0.037 | -0.076 | -0.055 | -2.020 | -0.007 |
| errors_5xx | -0.009 [-0.016, -0.002] | -0.019 | +0.000 | -0.012 | -0.004 | -0.001 | -0.002 | -0.007 | -0.026 | -0.010 | -0.163 | -0.014 |
| live_edge_miss | -0.008 [-0.020, +0.005] | -0.014 | -0.003 | -0.026 | -0.011 | -0.003 | -0.006 | +0.010 | -0.001 | -0.017 | -0.058 | -0.027 |
| live_edge_slow_origin | -0.138 [-0.181, -0.097] | -0.089 | -0.041 | -0.270 | -0.067 | -0.005 | -0.149 | -0.091 | -0.180 | -0.353 | -0.469 | -0.293 |

### Low-latency live

| cdn | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@3 | hlsjs@2 | shaka@2 | exoplayer@1 | fugu_lite@2 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| low_hit_rate | -0.044 [-0.077, -0.012] | -0.047 | -0.036 | -0.037 | -0.036 | -0.036 | -0.206 | +0.285 | -0.248 | -0.036 | -0.042 | -0.186 |
| cold_cache | -0.030 [-0.061, +0.002] | -0.043 | -0.030 | -0.035 | -0.030 | -0.030 | -0.142 | +0.338 | -0.267 | -0.030 | +0.005 | -0.164 |
| top_quality_cold | +0.000 [-0.030, +0.031] | -0.000 | -0.000 | +0.002 | -0.000 | -0.000 | -0.144 | +0.294 | -0.148 | -0.000 | +0.047 | -0.134 |
| tiered_shield | -0.029 [-0.045, -0.017] | -0.026 | -0.015 | -0.018 | -0.015 | -0.015 | -0.046 | +0.007 | -0.118 | -0.015 | -0.116 | -0.047 |
| slow_origin | -0.214 [-0.282, -0.148] | -0.101 | -0.083 | -0.075 | -0.083 | -0.083 | -1.164 | -0.035 | -0.221 | -0.082 | -3.213 | -1.063 |
| overloaded_edge | -0.061 [-0.095, -0.025] | -0.024 | -0.024 | -0.022 | -0.024 | -0.024 | -0.448 | +0.124 | -0.084 | -0.024 | -0.959 | -0.376 |
| node_failure | -0.031 [-0.062, -0.000] | -0.040 | -0.039 | -0.038 | -0.039 | -0.039 | -0.241 | +0.257 | -0.059 | -0.039 | -0.382 | -0.220 |
| errors_5xx | +0.017 [-0.012, +0.046] | -0.000 | +0.000 | +0.000 | +0.000 | +0.000 | -0.105 | +0.313 | -0.056 | +0.000 | -0.259 | -0.130 |
| live_edge_miss | -0.038 [-0.073, -0.002] | -0.032 | -0.030 | -0.025 | -0.030 | -0.030 | -0.347 | +0.361 | -0.180 | -0.030 | -0.416 | -0.178 |
| live_edge_slow_origin | -0.230 [-0.293, -0.164] | -0.101 | -0.081 | -0.073 | -0.081 | -0.081 | -1.148 | -0.135 | -0.289 | -0.079 | -2.931 | -0.713 |
| no_chunked_cdn | -0.579 [-0.673, -0.490] | -0.236 | -0.225 | -0.224 | -0.225 | -0.225 | -2.200 | -1.021 | -0.571 | -0.287 | -4.793 | -3.196 |

CDN diagnostics (means over algorithms):

| CDN | Hit ratio | TTFB hit (ms) | TTFB miss (ms) |
|---|---|---|---|
| all_hit | 1.00 | 158 | – |
| low_hit_rate | 0.37 | 105 | 237 |
| cold_cache | 0.48 | 86 | 242 |
| top_quality_cold | 0.53 | 104 | 235 |
| tiered_shield | 0.34 | 88 | 130 |
| slow_origin | 0.51 | 104 | 588 |
| overloaded_edge | 0.72 | 134 | 264 |
| node_failure | 0.41 | 117 | 261 |
| errors_5xx | 0.71 | 111 | 245 |
| live_edge_miss | 0.26 | 122 | 285 |
| live_edge_slow_origin | 0.29 | 118 | 585 |
| no_chunked_cdn | 0.21 | 125 | 1304 |

## Protocol setups: QoE change against HTTP/1.1 (paired)

### VOD

| protocol | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@3 | hlsjs@2 | shaka@2 | exoplayer@1 | fugu_lite@2 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| http/1.1-no-keepalive | -0.311 [-0.406, -0.224] | -0.332 | -0.369 | -0.386 | -0.391 | -0.383 | -0.171 | -0.337 | -0.174 | -0.252 | -1.285 | -0.390 |
| http/1.1-tls1.2 | -0.015 [-0.026, -0.006] | -0.039 | -0.008 | -0.017 | -0.010 | -0.017 | -0.005 | -0.034 | +0.006 | -0.012 | -0.046 | -0.009 |
| http/1.1-bbr | +0.301 [+0.260, +0.345] | +0.192 | +0.266 | +0.375 | +0.330 | +0.255 | +0.409 | +0.272 | +0.337 | +0.272 | +0.540 | +0.341 |
| http/3 | -0.231 [-0.299, -0.165] | -0.297 | -0.301 | -0.265 | -0.367 | -0.291 | -0.046 | -0.244 | -0.153 | -0.113 | -0.240 | -0.278 |
| http/3-bbr | +0.258 [+0.215, +0.302] | +0.118 | +0.232 | +0.351 | +0.286 | +0.219 | +0.406 | +0.157 | +0.295 | +0.257 | +0.388 | +0.311 |
| http/3-udp-blocked | -0.038 [-0.050, -0.027] | -0.067 | -0.026 | -0.044 | -0.023 | -0.033 | -0.006 | -0.071 | -0.041 | -0.030 | -0.085 | -0.019 |

### Live

| protocol | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@3 | hlsjs@2 | shaka@2 | exoplayer@1 | fugu_lite@2 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| http/1.1-no-keepalive | -0.175 [-0.221, -0.128] | -0.207 | -0.174 | -0.220 | -0.185 | -0.170 | -0.200 | -0.111 | -0.158 | -0.151 | -0.477 | -0.186 |
| http/1.1-tls1.2 | -0.008 [-0.012, -0.004] | -0.018 | +0.010 | -0.008 | -0.004 | -0.003 | -0.003 | -0.010 | -0.025 | -0.010 | -0.008 | -0.009 |
| http/1.1-bbr | +0.243 [+0.210, +0.275] | +0.294 | +0.075 | +0.374 | +0.161 | +0.040 | +0.351 | +0.291 | +0.333 | +0.266 | +1.098 | +0.430 |
| http/3 | -0.164 [-0.211, -0.123] | -0.160 | -0.223 | -0.143 | -0.322 | -0.172 | -0.136 | -0.088 | -0.152 | -0.084 | +0.483 | -0.149 |
| http/3-bbr | +0.217 [+0.185, +0.251] | +0.228 | +0.051 | +0.365 | +0.140 | +0.044 | +0.293 | +0.300 | +0.278 | +0.252 | +1.016 | +0.400 |
| http/3-udp-blocked | -0.034 [-0.040, -0.027] | -0.061 | +0.009 | -0.071 | -0.001 | -0.024 | -0.021 | -0.028 | -0.085 | -0.024 | -0.074 | -0.028 |

### Low-latency live

| protocol | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@3 | hlsjs@2 | shaka@2 | exoplayer@1 | fugu_lite@2 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| http/1.1-no-keepalive | -1.160 [-1.428, -0.896] | -1.163 | -1.162 | -1.161 | -1.162 | -1.162 | -1.304 | -1.033 | -1.132 | -1.163 | -2.065 | -1.496 |
| http/1.1-tls1.2 | -0.017 [-0.023, -0.012] | -0.025 | -0.011 | -0.013 | -0.011 | -0.011 | -0.015 | -0.011 | -0.052 | -0.011 | +0.015 | -0.024 |
| http/1.1-bbr | +0.070 [+0.048, +0.094] | +0.011 | +0.008 | +0.013 | +0.008 | +0.008 | +0.441 | +0.055 | +0.079 | +0.007 | +0.402 | +0.310 |
| http/3 | -0.034 [-0.050, -0.018] | -0.003 | -0.012 | -0.006 | -0.012 | -0.012 | -0.086 | -0.038 | -0.127 | -0.010 | +0.018 | -0.501 |
| http/3-bbr | +0.074 [+0.054, +0.096] | +0.038 | +0.018 | +0.028 | +0.018 | +0.018 | +0.324 | +0.055 | +0.145 | +0.020 | +0.217 | +0.224 |
| http/3-udp-blocked | -0.061 [-0.075, -0.047] | -0.106 | -0.047 | -0.062 | -0.047 | -0.047 | -0.049 | -0.035 | -0.113 | -0.048 | -0.103 | -0.052 |

Protocol diagnostics (means over algorithms, protocol part plus its HTTP/1.1 baseline):

| Protocol | Join delay (s) | Stall time (s) | Connections | Broken by handover |
|---|---|---|---|---|
| http/1.1 | 1.06 | 1.14 | 1.2 | 0.16 |
| http/1.1-no-keepalive | 1.19 | 5.16 | 66.2 | 0.17 |
| http/1.1-tls1.2 | 1.13 | 1.15 | 1.2 | 0.17 |
| http/1.1-bbr | 1.01 | 0.94 | 1.2 | 0.17 |
| http/3 | 1.19 | 1.20 | 1.0 | 0.00 |
| http/3-bbr | 0.97 | 1.00 | 1.0 | 0.00 |
| http/3-udp-blocked | 1.22 | 1.14 | 1.2 | 0.16 |

## Seen vs unseen network categories (core part)

The learned algorithms (`fugu_lite`, `pensieve`) were trained only on the *seen* categories (dynamic, congestion, outage, rtt), with other seeds and other 4G logs than this matrix uses. *Unseen* categories never appeared in training; neither did any CDN condition or protocol setup. Mean rank within each instance (1 = best).

| Algorithm | VOD seen | VOD unseen | Live seen | Live unseen | Low-latency live seen | Low-latency live unseen |
|---|---|---|---|---|---|---|
| throughput@1 | 8.5 | 7.8 | 7.0 | 6.2 | 5.7 | 5.9 |
| bba-pensieve@1 | 4.9 | 4.6 | 7.1 | 6.9 | 8.5 | 8.2 |
| robust_mpc@1 | 2.9 | **2.3** | 3.2 | **2.5** | 7.0 | 6.9 |
| bba0@1 | 3.1 | 3.0 | 4.4 | 4.6 | 8.5 | 8.2 |
| bola@1 | 5.4 | 5.4 | 8.0 | 7.9 | 8.5 | 8.2 |
| dashjs-dynamic@3 | 7.9 | 8.2 | 6.1 | 6.3 | 2.3 | 3.0 |
| hlsjs@2 | 9.1 | 8.2 | 8.6 | 7.3 | 4.3 | 4.4 |
| shaka@2 | 9.6 | 9.5 | 8.0 | 7.6 | 4.9 | 5.1 |
| exoplayer@1 | 8.6 | 8.3 | 8.6 | 8.4 | 9.6 | 8.9 |
| fugu_lite@2 | **2.4** | 4.1 | **2.3** | 3.8 | 5.0 | 4.7 |
| pensieve@1 | 3.6 | 4.7 | 2.7 | 4.7 | **1.6** | **2.5** |

Guard fallbacks across all runs: 0.
