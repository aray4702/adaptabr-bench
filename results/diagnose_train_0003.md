# Diagnosis: train_0003

VOD, synthetic_vod_s31, 48 segments. Link average 2.09 Mbps over 541 s.
Link below 100 kbps for 5 s or more: t=171-220 s.

- **throughput@1**: 0.0 s stalled in 0 stalls, avg bitrate 1973 kbps, 12 switches.
  Buffer peaked at 58.4 s; last download finished at t=135 s.
- **bba-pensieve@1**: 47.4 s stalled in 1 stalls, avg bitrate 2498 kbps, 24 switches.
  Buffer peaked at 17.3 s; last download finished at t=227 s.
  Worst stall 47.4 s at t=178 s: segment 44 was requested at t=170 s at 750 kbps with 8.1 s of buffer; the link averaged 49 kbps while it downloaded (55.6 s).
- **robust_mpc@1**: 45.3 s stalled in 1 stalls, avg bitrate 2526 kbps, 11 switches.
  Buffer peaked at 27.7 s; last download finished at t=228 s.
  Worst stall 45.3 s at t=182 s: segment 45 was requested at t=160 s at 4300 kbps with 21.8 s of buffer; the link averaged 236 kbps while it downloaded (67.2 s).
- **bba0@1**: 57.5 s stalled in 1 stalls, avg bitrate 2689 kbps, 13 switches.
  Buffer peaked at 17.3 s; last download finished at t=238 s.
  Worst stall 57.5 s at t=170 s: segment 42 was requested at t=158 s at 4300 kbps with 12.0 s of buffer; the link averaged 281 kbps while it downloaded (69.5 s).
- **bola@1**: 47.3 s stalled in 1 stalls, avg bitrate 2500 kbps, 27 switches.
  Buffer peaked at 19.5 s; last download finished at t=227 s.
  Worst stall 47.3 s at t=178 s: segment 44 was requested at t=169 s at 750 kbps with 8.3 s of buffer; the link averaged 49 kbps while it downloaded (55.6 s).
- **dashjs-dynamic@2**: 0.0 s stalled in 0 stalls, avg bitrate 1853 kbps, 4 switches.
  Buffer peaked at 58.4 s; last download finished at t=135 s.
