# Diagnosis: train_0003

VOD, synthetic_vod_s31, 48 segments. Link average 2.09 Mbps over 541 s.
Link below 100 kbps for 5 s or more: t=171-220 s.

- **throughput@1**: 0.0 s stalled in 0 stalls, avg bitrate 1784 kbps, 12 switches.
  Buffer peaked at 58.4 s; last download finished at t=135 s.
- **bba-pensieve@1**: 70.5 s stalled in 1 stalls, avg bitrate 2443 kbps, 28 switches.
  Buffer peaked at 16.9 s; last download finished at t=257 s.
  Worst stall 70.5 s at t=174 s: segment 43 was requested at t=164 s at 1200 kbps with 10.2 s of buffer; the link averaged 853 kbps while it downloaded (80.7 s).
- **robust_mpc@1**: 73.3 s stalled in 1 stalls, avg bitrate 2481 kbps, 13 switches.
  Buffer peaked at 24.6 s; last download finished at t=257 s.
  Worst stall 73.3 s at t=178 s: segment 44 was requested at t=162 s at 4300 kbps with 16.1 s of buffer; the link averaged 893 kbps while it downloaded (89.4 s).
- **bba0@1**: 77.2 s stalled in 1 stalls, avg bitrate 2518 kbps, 15 switches.
  Buffer peaked at 17.6 s; last download finished at t=261 s.
  Worst stall 77.2 s at t=170 s: segment 42 was requested at t=159 s at 2850 kbps with 10.5 s of buffer; the link averaged 887 kbps while it downloaded (87.7 s).
- **bola@1**: 47.4 s stalled in 2 stalls, avg bitrate 2415 kbps, 29 switches.
  Buffer peaked at 18.3 s; last download finished at t=227 s.
  Worst stall 40.7 s at t=174 s: segment 43 was requested at t=163 s at 1200 kbps with 10.9 s of buffer; the link averaged 85 kbps while it downloaded (51.6 s).
- **dashjs-dynamic@3**: 0.0 s stalled in 0 stalls, avg bitrate 1874 kbps, 4 switches.
  Buffer peaked at 58.4 s; last download finished at t=135 s.
