# Test matrix results

Chunk-level simulation, sim 0.2.0. 30228 runs: 2748 instances (3 seeds per case) × 11 algorithms.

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
| throughput@1 | 8.2 | 6.6 | 6.0 |
| bba-pensieve@1 | 5.1 | 7.5 | 8.4 |
| robust_mpc@1 | 2.8 | 3.1 | 7.4 |
| bba0@1 | 3.2 | 4.9 | 8.4 |
| bola@1 | 5.6 | 8.4 | 8.4 |
| dashjs-dynamic@2 | 7.6 | 5.8 | 2.7 |
| hlsjs@1 | 8.8 | 7.8 | 4.4 |
| shaka@1 | 9.0 | 7.0 | 5.1 |
| exoplayer@1 | 8.8 | 8.8 | 9.6 |
| fugu_lite@1 | **2.7** | **2.6** | 3.9 |
| pensieve@1 | 4.1 | 3.5 | **1.9** |

Among the 9 hand-designed algorithms only (learned ones left out, as in phase 2):

| Algorithm | VOD (mean rank) | Live (mean rank) | Low-latency live (mean rank) |
|---|---|---|---|
| throughput@1 | 6.4 | 5.0 | 4.2 |
| bba-pensieve@1 | 3.6 | 5.7 | 6.6 |
| robust_mpc@1 | **1.9** | **1.9** | 5.6 |
| bba0@1 | 2.1 | 3.3 | 6.6 |
| bola@1 | 4.0 | 6.6 | 6.6 |
| dashjs-dynamic@2 | 5.9 | 4.2 | **1.8** |
| hlsjs@1 | 7.0 | 6.0 | 2.8 |
| shaka@1 | 7.1 | 5.3 | 3.3 |
| exoplayer@1 | 6.9 | 7.0 | 7.8 |

Mean QoE per segment (not comparable across modes):

| Algorithm | VOD | Live | Low-latency live |
|---|---|---|---|
| throughput@1 | 0.299 | 0.996 | -0.466 |
| bba-pensieve@1 | 1.056 | 0.780 | -0.535 |
| robust_mpc@1 | 1.342 | 1.480 | -0.521 |
| bba0@1 | 1.232 | 1.110 | -0.535 |
| bola@1 | 1.024 | 0.707 | -0.535 |
| dashjs-dynamic@2 | 0.424 | 1.113 | 0.625 |
| hlsjs@1 | 0.340 | 0.866 | -0.196 |
| shaka@1 | 0.141 | 0.979 | -0.373 |
| exoplayer@1 | 0.437 | 0.747 | -0.539 |
| fugu_lite@1 | 1.256 | 1.504 | 0.238 |
| pensieve@1 | 1.106 | 1.416 | 0.750 |

## VOD: mean rank by network category

| Algorithm | dynamic | congestion | outage | loss | reorder | rtt | long_rtt | handover | combined |
|---|---|---|---|---|---|---|---|---|---|
| throughput@1 | 8.6 | 9.1 | 8.1 | 8.3 | 7.2 | 8.6 | 8.7 | 7.7 | **4.8** |
| bba-pensieve@1 | 4.6 | 5.2 | 5.5 | 5.2 | 5.7 | 5.9 | 5.5 | 4.0 | 6.0 |
| robust_mpc@1 | 3.4 | 3.5 | **2.2** | 2.5 | 1.7 | 2.3 | **2.3** | 2.7 | 5.2 |
| bba0@1 | 3.2 | 3.0 | 3.4 | 3.6 | 3.3 | 3.2 | 2.7 | **2.4** | 6.2 |
| bola@1 | 4.8 | 6.0 | 5.8 | 5.6 | 6.5 | 6.3 | 6.1 | 4.9 | 6.1 |
| dashjs-dynamic@2 | 7.8 | 7.2 | 8.1 | 7.9 | 7.9 | 7.7 | 8.0 | 7.4 | **4.8** |
| hlsjs@1 | 9.5 | 9.8 | 9.2 | 8.3 | 9.1 | 8.8 | 8.0 | 9.2 | **4.8** |
| shaka@1 | 9.5 | 8.9 | 8.9 | 10.2 | 9.1 | 8.0 | 8.5 | 8.1 | 9.8 |
| exoplayer@1 | 8.2 | 8.8 | 9.1 | 8.7 | 10.1 | 10.0 | 9.8 | 8.7 | **4.8** |
| fugu_lite@1 | **2.6** | **2.0** | 2.2 | **2.0** | **1.4** | **1.1** | 2.3 | 4.5 | 8.0 |
| pensieve@1 | 3.7 | 2.6 | 3.5 | 3.5 | 4.0 | 4.2 | 4.1 | 6.3 | 5.6 |

## VOD: mean rank by user behaviour

| Algorithm | continuous | occasional_seek | repeated_seek | long_pause | short_video_swipe |
|---|---|---|---|---|---|
| throughput@1 | 6.8 | 7.5 | 9.0 | 8.1 | 9.7 |
| bba-pensieve@1 | 6.2 | 5.3 | 5.0 | 3.9 | 5.0 |
| robust_mpc@1 | **2.6** | 3.0 | 2.5 | 3.6 | 2.6 |
| bba0@1 | 3.1 | **3.0** | 3.2 | 2.5 | 4.2 |
| bola@1 | 6.5 | 5.9 | 5.3 | 4.4 | 5.6 |
| dashjs-dynamic@2 | 5.6 | 8.2 | 8.2 | 6.6 | 9.6 |
| hlsjs@1 | 9.5 | 8.5 | 8.9 | 9.8 | 7.5 |
| shaka@1 | 8.4 | 8.6 | 9.4 | 8.8 | 10.0 |
| exoplayer@1 | 9.2 | 9.5 | 8.7 | 9.3 | 7.1 |
| fugu_lite@1 | 3.7 | 3.0 | **1.9** | **2.5** | **2.4** |
| pensieve@1 | 4.2 | 3.4 | 4.0 | 6.4 | 2.5 |

## Live: mean rank by network category

| Algorithm | dynamic | congestion | outage | loss | reorder | rtt | long_rtt | handover | combined |
|---|---|---|---|---|---|---|---|---|---|
| throughput@1 | 7.1 | 7.4 | 7.3 | 6.8 | 5.8 | 6.7 | 7.3 | 4.6 | **4.7** |
| bba-pensieve@1 | 7.0 | 7.4 | 7.1 | 6.7 | 7.3 | 8.6 | 8.6 | 8.3 | 6.6 |
| robust_mpc@1 | 3.6 | 4.0 | 2.9 | 2.5 | 2.3 | 2.7 | 3.0 | **2.5** | **4.7** |
| bba0@1 | 4.2 | 4.8 | 4.4 | 4.4 | 4.2 | 5.5 | 5.2 | 5.9 | 6.5 |
| bola@1 | 7.9 | 8.3 | 8.4 | 7.1 | 8.8 | 9.8 | 9.7 | 9.1 | 6.0 |
| dashjs-dynamic@2 | 6.1 | 6.5 | 6.9 | 6.4 | 5.4 | 5.5 | 4.8 | 4.8 | **4.7** |
| hlsjs@1 | 8.5 | 8.3 | 8.7 | 8.1 | 9.4 | 7.6 | 5.9 | 7.3 | **4.7** |
| shaka@1 | 7.8 | 7.1 | 6.8 | 8.7 | 7.2 | 6.0 | 6.1 | 4.6 | 9.4 |
| exoplayer@1 | 8.4 | 8.8 | 9.2 | 9.5 | 10.6 | 9.7 | 9.4 | 8.2 | **4.7** |
| fugu_lite@1 | **2.5** | **1.5** | **1.6** | **1.6** | **1.0** | **1.0** | 3.2 | 4.9 | 8.3 |
| pensieve@1 | 2.8 | 1.8 | 2.7 | 4.3 | 3.8 | 3.0 | **2.9** | 5.8 | 5.8 |

## Live: mean rank by user behaviour

| Algorithm | continuous | pause_behind_edge | dvr_seek_back | channel_switch |
|---|---|---|---|---|
| throughput@1 | 4.9 | 7.2 | 6.9 | 7.6 |
| bba-pensieve@1 | 9.3 | 6.1 | 7.3 | 7.2 |
| robust_mpc@1 | 3.8 | 2.8 | **2.6** | 3.2 |
| bba0@1 | 6.8 | 4.3 | 3.7 | 4.6 |
| bola@1 | 10.1 | 7.1 | 7.9 | 8.5 |
| dashjs-dynamic@2 | 4.5 | 5.6 | 5.5 | 7.7 |
| hlsjs@1 | 6.6 | 9.1 | 8.8 | 6.6 |
| shaka@1 | 5.3 | 7.5 | 7.4 | 7.9 |
| exoplayer@1 | 8.3 | 9.8 | 9.3 | 7.9 |
| fugu_lite@1 | **3.1** | **2.1** | 2.7 | 2.7 |
| pensieve@1 | 3.3 | 4.5 | 3.8 | **2.3** |

## Low-latency live: mean rank by network category

| Algorithm | dynamic | congestion | outage | loss | reorder | rtt | long_rtt | handover | combined |
|---|---|---|---|---|---|---|---|---|---|
| throughput@1 | 5.6 | 5.8 | 6.0 | 6.7 | 6.0 | 6.7 | 6.2 | 5.6 | **5.3** |
| bba-pensieve@1 | 8.2 | 9.1 | 9.1 | 8.1 | 9.2 | 8.6 | 7.6 | 9.2 | **5.3** |
| robust_mpc@1 | 7.5 | 6.9 | 7.3 | 9.0 | 7.0 | 7.8 | 6.7 | 7.4 | **5.3** |
| bba0@1 | 8.2 | 9.1 | 9.1 | 8.1 | 9.2 | 8.6 | 7.6 | 9.2 | **5.3** |
| bola@1 | 8.2 | 9.1 | 9.1 | 8.1 | 9.2 | 8.6 | 7.6 | 9.2 | **5.3** |
| dashjs-dynamic@2 | 2.8 | 3.1 | 2.0 | **1.6** | **1.3** | 2.2 | 5.0 | **1.7** | **5.3** |
| hlsjs@1 | 4.7 | 3.8 | 4.5 | 5.1 | 4.0 | 3.7 | 3.9 | 4.4 | **5.3** |
| shaka@1 | 4.7 | 5.5 | 4.5 | 4.2 | 5.0 | 5.0 | 6.1 | 4.4 | 9.3 |
| exoplayer@1 | 9.2 | 10.4 | 10.5 | 9.3 | 10.5 | 10.8 | 9.3 | 9.6 | **5.3** |
| fugu_lite@1 | 5.3 | 2.2 | 3.0 | 3.9 | 1.9 | 3.1 | 3.4 | 3.0 | 9.2 |
| pensieve@1 | **1.6** | **1.1** | **1.0** | 1.9 | 2.8 | **1.1** | **2.5** | 2.3 | **5.3** |

## Low-latency live: mean rank by user behaviour

| Algorithm | continuous | short_pause_catch_up | channel_switch |
|---|---|---|---|
| throughput@1 | 6.0 | 6.0 | 5.8 |
| bba-pensieve@1 | 8.4 | 8.4 | 8.3 |
| robust_mpc@1 | 7.5 | 7.4 | 7.4 |
| bba0@1 | 8.4 | 8.4 | 8.3 |
| bola@1 | 8.4 | 8.4 | 8.3 |
| dashjs-dynamic@2 | 2.5 | 2.7 | 2.9 |
| hlsjs@1 | 4.4 | 4.3 | 4.6 |
| shaka@1 | 5.0 | 5.1 | 5.1 |
| exoplayer@1 | 9.6 | 9.6 | 9.5 |
| fugu_lite@1 | 3.7 | 4.0 | 4.1 |
| pensieve@1 | **2.0** | **1.9** | **1.8** |

## Behaviour metrics (core part, means over networks and seeds)

| Metric | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@2 | hlsjs@1 | shaka@1 | exoplayer@1 | fugu_lite@1 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| VOD seek latency (s), occasional seeks | 3.84 | 1.06 | 1.16 | 1.06 | 1.06 | 3.71 | 3.09 | 3.74 | 2.90 | 1.12 | 1.08 |
| VOD seek latency (s), repeated seeks | 4.00 | 0.95 | 0.97 | 0.95 | 0.95 | 3.91 | 3.31 | 3.96 | 2.77 | 0.99 | 0.95 |
| VOD startup per short video (s) | 3.09 | 0.85 | 0.89 | 0.85 | 0.85 | 3.06 | 2.52 | 3.09 | 2.29 | 0.94 | 0.88 |
| VOD stall time (s), long pause | 0.46 | 4.58 | 1.25 | 5.55 | 4.62 | 0.45 | 0.40 | 0.38 | 0.40 | 7.43 | 3.32 |
| Live latency, mean (s) | 16.51 | 15.62 | 16.16 | 15.79 | 15.61 | 16.06 | 15.89 | 17.14 | 15.85 | 16.64 | 16.28 |
| Live latency, p95 (s) | 17.98 | 16.63 | 17.48 | 16.89 | 16.63 | 17.31 | 17.03 | 18.39 | 16.97 | 18.29 | 17.64 |
| Live DVR seek latency (s) | 4.29 | 1.08 | 1.08 | 1.08 | 1.08 | 4.29 | 3.56 | 4.14 | 3.11 | 1.19 | 1.08 |
| Live channel-switch startup (s) | 3.00 | 0.86 | 0.86 | 0.86 | 0.86 | 2.95 | 2.39 | 3.12 | 2.20 | 0.89 | 0.89 |
| LL latency error |lat − 3 s| (s) | 0.22 | 0.22 | 0.22 | 0.22 | 0.22 | 0.42 | 0.26 | 0.24 | 0.22 | 0.41 | 0.37 |
| LL mean |playback rate − 1| | 0.012 | 0.012 | 0.012 | 0.012 | 0.012 | 0.024 | 0.014 | 0.013 | 0.012 | 0.023 | 0.027 |
| LL jumps to live edge after a pause | 1.93 | 1.93 | 1.93 | 1.93 | 1.93 | 2.10 | 1.97 | 1.85 | 1.93 | 2.35 | 1.96 |
| LL channel-switch startup (s) | 0.34 | 0.34 | 0.34 | 0.34 | 0.34 | 0.60 | 0.41 | 0.39 | 0.34 | 0.58 | 0.53 |

## CDN conditions: QoE change against all hits (paired)

### VOD

| cdn | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@2 | hlsjs@1 | shaka@1 | exoplayer@1 | fugu_lite@1 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| low_hit_rate | -0.043 [-0.065, -0.018] | +0.017 | -0.051 | -0.101 | -0.035 | -0.055 | -0.091 | -0.055 | -0.052 | +0.039 | -0.201 | -0.029 |
| cold_cache | -0.038 [-0.056, -0.018] | -0.001 | -0.040 | -0.057 | -0.055 | -0.046 | -0.067 | -0.054 | -0.027 | +0.002 | -0.183 | -0.019 |
| top_quality_cold | -0.028 [-0.045, -0.010] | +0.031 | -0.020 | -0.053 | -0.012 | -0.026 | -0.081 | -0.036 | -0.038 | -0.019 | -0.155 | +0.019 |
| tiered_shield | -0.011 [-0.027, +0.008] | +0.045 | -0.001 | -0.068 | +0.015 | -0.025 | -0.018 | -0.030 | +0.003 | -0.016 | -0.056 | +0.008 |
| slow_origin | -0.319 [-0.363, -0.274] | -0.277 | -0.310 | -0.333 | -0.296 | -0.318 | -0.343 | -0.389 | -0.338 | -0.272 | -1.484 | -0.408 |
| overloaded_edge | -0.355 [-0.404, -0.311] | -0.441 | -0.235 | -0.330 | -0.307 | -0.232 | -0.426 | -0.437 | -0.460 | -0.330 | -0.414 | -0.391 |
| node_failure | -0.089 [-0.108, -0.069] | -0.019 | -0.092 | -0.093 | -0.094 | -0.090 | -0.161 | -0.108 | -0.108 | -0.034 | -0.523 | -0.085 |
| errors_5xx | -0.010 [-0.018, -0.001] | +0.003 | -0.006 | -0.021 | -0.002 | +0.005 | -0.013 | -0.015 | -0.009 | -0.028 | -0.051 | -0.005 |

### Live

| cdn | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@2 | hlsjs@1 | shaka@1 | exoplayer@1 | fugu_lite@1 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| low_hit_rate | -0.048 [-0.062, -0.035] | -0.092 | -0.026 | -0.092 | -0.003 | -0.031 | -0.037 | -0.033 | -0.035 | -0.082 | -0.175 | -0.033 |
| cold_cache | -0.038 [-0.053, -0.024] | -0.072 | -0.011 | -0.103 | +0.009 | -0.019 | -0.017 | -0.023 | -0.054 | -0.055 | -0.146 | -0.017 |
| top_quality_cold | -0.021 [-0.031, -0.012] | -0.070 | -0.002 | -0.014 | -0.004 | +0.000 | -0.010 | -0.008 | -0.040 | -0.039 | -0.124 | +0.018 |
| tiered_shield | -0.008 [-0.014, -0.003] | -0.019 | -0.003 | -0.026 | -0.006 | -0.007 | -0.001 | -0.008 | +0.012 | -0.017 | +0.001 | +0.008 |
| slow_origin | -0.194 [-0.226, -0.164] | -0.280 | -0.027 | -0.288 | -0.037 | -0.042 | -0.218 | -0.230 | -0.256 | -0.366 | -1.444 | -0.393 |
| overloaded_edge | -0.202 [-0.229, -0.176] | -0.312 | -0.041 | -0.271 | -0.131 | -0.031 | -0.233 | -0.268 | -0.307 | -0.224 | -0.303 | -0.330 |
| node_failure | -0.039 [-0.049, -0.030] | -0.042 | -0.007 | -0.075 | -0.020 | -0.015 | -0.027 | -0.025 | -0.056 | -0.087 | -0.763 | -0.030 |
| errors_5xx | -0.013 [-0.019, -0.006] | -0.027 | -0.001 | -0.003 | -0.002 | -0.001 | -0.007 | -0.010 | -0.045 | -0.016 | -0.059 | -0.007 |
| live_edge_miss | -0.030 [-0.044, -0.017] | -0.051 | -0.005 | -0.056 | -0.023 | -0.002 | -0.004 | -0.006 | -0.060 | -0.065 | -0.007 | -0.001 |
| live_edge_slow_origin | -0.119 [-0.159, -0.077] | -0.059 | -0.030 | -0.255 | -0.073 | -0.007 | -0.085 | -0.132 | -0.112 | -0.321 | -0.338 | -0.268 |

### Low-latency live

| cdn | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@2 | hlsjs@1 | shaka@1 | exoplayer@1 | fugu_lite@1 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| low_hit_rate | -0.058 [-0.080, -0.038] | -0.058 | -0.037 | -0.034 | -0.037 | -0.037 | -0.244 | +0.045 | -0.085 | -0.035 | -0.142 | -0.134 |
| cold_cache | -0.038 [-0.057, -0.019] | -0.057 | -0.030 | -0.031 | -0.030 | -0.030 | -0.175 | +0.120 | -0.080 | -0.029 | -0.107 | -0.148 |
| top_quality_cold | -0.003 [-0.022, +0.016] | -0.001 | +0.000 | +0.000 | +0.000 | +0.000 | -0.154 | +0.135 | -0.010 | +0.001 | -0.155 | -0.138 |
| tiered_shield | -0.021 [-0.028, -0.015] | -0.040 | -0.015 | -0.015 | -0.015 | -0.015 | -0.080 | +0.007 | -0.003 | -0.015 | -0.473 | -0.024 |
| slow_origin | -0.208 [-0.259, -0.161] | -0.107 | -0.083 | -0.082 | -0.083 | -0.083 | -0.814 | -0.275 | -0.260 | -0.082 | -1.839 | -1.344 |
| overloaded_edge | -0.090 [-0.129, -0.055] | -0.024 | -0.023 | -0.023 | -0.023 | -0.023 | -0.488 | -0.102 | -0.080 | -0.022 | -0.392 | -0.367 |
| node_failure | -0.056 [-0.080, -0.034] | -0.044 | -0.043 | -0.042 | -0.043 | -0.043 | -0.268 | +0.050 | -0.032 | -0.042 | -0.411 | -0.213 |
| errors_5xx | +0.003 [-0.016, +0.021] | +0.000 | +0.000 | +0.000 | +0.000 | +0.000 | -0.117 | +0.120 | +0.020 | +0.001 | -0.247 | -0.129 |
| live_edge_miss | -0.046 [-0.073, -0.021] | -0.044 | -0.030 | -0.025 | -0.030 | -0.030 | -0.279 | +0.094 | -0.039 | -0.030 | -0.301 | -0.214 |
| live_edge_slow_origin | -0.223 [-0.279, -0.172] | -0.110 | -0.082 | -0.082 | -0.082 | -0.082 | -0.948 | -0.356 | -0.183 | -0.080 | -1.528 | -0.768 |
| no_chunked_cdn | -0.631 [-0.724, -0.540] | -0.277 | -0.251 | -0.254 | -0.251 | -0.251 | -2.105 | -1.525 | -0.458 | -0.307 | -4.734 | -3.245 |

CDN diagnostics (means over algorithms):

| CDN | Hit ratio | TTFB hit (ms) | TTFB miss (ms) |
|---|---|---|---|
| all_hit | 1.00 | 160 | – |
| low_hit_rate | 0.37 | 129 | 262 |
| cold_cache | 0.48 | 117 | 263 |
| top_quality_cold | 0.55 | 133 | 251 |
| tiered_shield | 0.35 | 115 | 154 |
| slow_origin | 0.50 | 127 | 612 |
| overloaded_edge | 0.71 | 159 | 289 |
| node_failure | 0.41 | 145 | 286 |
| errors_5xx | 0.71 | 136 | 271 |
| live_edge_miss | 0.26 | 160 | 304 |
| live_edge_slow_origin | 0.27 | 150 | 606 |
| no_chunked_cdn | 0.21 | 155 | 1292 |

## Protocol setups: QoE change against HTTP/1.1 (paired)

### VOD

| protocol | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@2 | hlsjs@1 | shaka@1 | exoplayer@1 | fugu_lite@1 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| http/1.1-no-keepalive | -0.244 [-0.290, -0.204] | -0.196 | -0.219 | -0.261 | -0.243 | -0.192 | -0.548 | -0.224 | -0.182 | -0.135 | -1.074 | -0.252 |
| http/1.1-tls1.2 | -0.013 [-0.017, -0.008] | -0.004 | -0.005 | -0.020 | -0.014 | -0.007 | -0.020 | -0.011 | -0.022 | -0.010 | -0.052 | -0.009 |
| http/1.1-bbr | +0.276 [+0.235, +0.317] | +0.264 | +0.246 | +0.373 | +0.303 | +0.234 | +0.277 | +0.244 | +0.317 | +0.226 | +0.387 | +0.318 |
| http/3 | +0.017 [+0.011, +0.023] | +0.024 | +0.014 | +0.023 | +0.012 | +0.014 | +0.027 | +0.019 | +0.011 | +0.009 | +0.024 | +0.017 |
| http/3-bbr | +0.293 [+0.251, +0.334] | +0.290 | +0.267 | +0.399 | +0.317 | +0.245 | +0.304 | +0.264 | +0.315 | +0.234 | +0.405 | +0.336 |
| http/3-udp-blocked | -0.029 [-0.036, -0.022] | -0.024 | -0.025 | -0.039 | -0.014 | -0.021 | -0.039 | -0.033 | -0.044 | -0.024 | -0.055 | -0.022 |

### Live

| protocol | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@2 | hlsjs@1 | shaka@1 | exoplayer@1 | fugu_lite@1 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| http/1.1-no-keepalive | -0.183 [-0.220, -0.148] | -0.216 | -0.064 | -0.291 | -0.098 | -0.055 | -0.306 | -0.280 | -0.197 | -0.141 | -0.756 | -0.167 |
| http/1.1-tls1.2 | -0.011 [-0.016, -0.006] | -0.022 | +0.000 | -0.011 | +0.001 | +0.002 | -0.029 | -0.011 | -0.018 | -0.010 | -0.040 | -0.011 |
| http/1.1-bbr | +0.234 [+0.200, +0.272] | +0.325 | +0.055 | +0.372 | +0.113 | +0.046 | +0.323 | +0.257 | +0.362 | +0.254 | +0.381 | +0.413 |
| http/3 | +0.030 [+0.023, +0.039] | +0.040 | -0.005 | +0.082 | -0.002 | +0.010 | +0.037 | +0.029 | +0.050 | +0.032 | +0.024 | +0.025 |
| http/3-bbr | +0.264 [+0.230, +0.301] | +0.370 | +0.050 | +0.455 | +0.092 | +0.056 | +0.361 | +0.286 | +0.421 | +0.287 | +0.410 | +0.438 |
| http/3-udp-blocked | -0.030 [-0.036, -0.024] | -0.067 | -0.006 | -0.074 | +0.005 | -0.011 | -0.022 | -0.024 | -0.048 | -0.024 | -0.047 | -0.008 |

### Low-latency live

| protocol | Hand-designed algorithms [95% CI] | throughput@1 | bba-pensieve@1 | robust_mpc@1 | bba0@1 | bola@1 | dashjs-dynamic@2 | hlsjs@1 | shaka@1 | exoplayer@1 | fugu_lite@1 | pensieve@1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| http/1.1-no-keepalive | -0.417 [-0.526, -0.314] | -0.248 | -0.245 | -0.243 | -0.245 | -0.245 | -1.263 | -0.767 | -0.256 | -0.243 | -1.415 | -0.545 |
| http/1.1-tls1.2 | -0.017 [-0.022, -0.012] | -0.034 | -0.012 | -0.011 | -0.012 | -0.012 | -0.027 | -0.016 | -0.019 | -0.012 | -0.035 | -0.014 |
| http/1.1-bbr | +0.070 [+0.053, +0.091] | +0.023 | +0.009 | +0.013 | +0.009 | +0.009 | +0.384 | +0.101 | +0.076 | +0.008 | +0.323 | +0.520 |
| http/3 | +0.029 [+0.024, +0.034] | +0.038 | +0.021 | +0.047 | +0.021 | +0.021 | +0.027 | +0.007 | +0.059 | +0.022 | +0.021 | +0.050 |
| http/3-bbr | +0.098 [+0.080, +0.119] | +0.064 | +0.030 | +0.064 | +0.030 | +0.030 | +0.411 | +0.108 | +0.118 | +0.030 | +0.343 | +0.573 |
| http/3-udp-blocked | -0.065 [-0.071, -0.061] | -0.112 | -0.046 | -0.060 | -0.046 | -0.046 | -0.050 | -0.041 | -0.140 | -0.047 | -0.070 | -0.055 |

Protocol diagnostics (means over algorithms, protocol part plus its HTTP/1.1 baseline):

| Protocol | Join delay (s) | Stall time (s) | Connections | Broken by handover |
|---|---|---|---|---|
| http/1.1 | 0.96 | 0.70 | 1.2 | 0.17 |
| http/1.1-no-keepalive | 1.06 | 2.40 | 67.1 | 0.17 |
| http/1.1-tls1.2 | 1.04 | 0.73 | 1.2 | 0.17 |
| http/1.1-bbr | 0.90 | 0.65 | 1.2 | 0.17 |
| http/3 | 0.89 | 0.64 | 1.0 | 0.00 |
| http/3-bbr | 0.83 | 0.59 | 1.0 | 0.00 |
| http/3-udp-blocked | 1.13 | 0.70 | 1.2 | 0.17 |

## Seen vs unseen network categories (core part)

The learned algorithms (`fugu_lite`, `pensieve`) were trained only on the *seen* categories (dynamic, congestion, outage, rtt), with other seeds and other 4G logs than this matrix uses. *Unseen* categories never appeared in training; neither did any CDN condition or protocol setup. Mean rank within each instance (1 = best).

| Algorithm | VOD seen | VOD unseen | Live seen | Live unseen | Low-latency live seen | Low-latency live unseen |
|---|---|---|---|---|---|---|
| throughput@1 | 8.6 | 7.8 | 7.1 | 6.1 | 5.9 | 6.1 |
| bba-pensieve@1 | 5.1 | 5.1 | 7.3 | 7.7 | 8.6 | 8.1 |
| robust_mpc@1 | 3.0 | **2.7** | 3.3 | **2.8** | 7.4 | 7.4 |
| bba0@1 | 3.2 | 3.2 | 4.6 | 5.2 | 8.6 | 8.1 |
| bola@1 | 5.5 | 5.7 | 8.4 | 8.4 | 8.6 | 8.1 |
| dashjs-dynamic@2 | 7.8 | 7.5 | 6.3 | 5.3 | 2.6 | 2.9 |
| hlsjs@1 | 9.4 | 8.2 | 8.4 | 7.1 | 4.3 | 4.5 |
| shaka@1 | 9.0 | 9.0 | 7.2 | 6.8 | 4.8 | 5.3 |
| exoplayer@1 | 8.8 | 8.8 | 8.8 | 8.8 | 9.9 | 9.1 |
| fugu_lite@1 | **2.2** | 3.2 | **1.9** | 3.5 | 4.0 | 3.8 |
| pensieve@1 | 3.6 | 4.7 | 2.7 | 4.4 | **1.3** | **2.6** |

Guard fallbacks across all runs: 0.
