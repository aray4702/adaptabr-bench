# Real-world check: dash.js in Chrome vs the simulator

Real dash.js 5.3.0 (https://cdn.dashjs.org/latest/modern/umd/dash.all.min.js) with default settings plays the first
30 segments (120 s) of the DASH-IF test stream https://dash.akamaized.net/akamai/bbb_30fps/bbb_30fps.mpd in headless Google Chrome over the real
internet. Chrome's DevTools network throttling replays a bench bandwidth trace every 0.5 s and adds
80 ms per request. The simulator runs `dashjs-dynamic@3` on the same trace with the stream's real
segment sizes (video + audio), 80 ms RTT and a 12 s buffer target (dash.js
stableBufferTime). Ladder: 254, 507, 760, 1013, 1255, 1884, 3134, 4953, 9915, 14932 kbps.
Unthrottled download speed measured before the runs: 76.4 Mbps.

| Trace | Run | Bitrate kbps real / sim | Switches real / sim | Stall s real / sim | Startup s real / sim | QoE real / sim | Same quality |
|---|---|---|---|---|---|---|---|
| markov | 0 | 1378 / 1024 | 9 / 11 | 0.00 / 0.00 | 1.51 / 0.63 | 0.88 / 0.71 | 50% exact, 73% within one step |
| markov | 1 | 1378 / 1024 | 8 / 11 | 0.00 / 0.00 | 1.43 / 0.63 | 0.93 / 0.71 | 50% exact, 77% within one step |
| step_drop | 0 | 1587 / 1596 | 6 / 3 | 0.00 / 0.00 | 0.99 / 0.54 | 1.24 / 1.33 | 60% exact, 97% within one step |
| step_drop | 1 | 1742 / 1596 | 2 / 3 | 0.00 / 0.00 | 1.01 / 0.54 | 1.43 / 1.33 | 90% exact, 93% within one step |
| oscillation | 0 | 1846 / 1515 | 1 / 8 | 0.00 / 0.00 | 1.29 / 0.62 | 1.62 / 1.22 | 47% exact, 97% within one step |
| oscillation | 1 | 1846 / 1515 | 1 / 8 | 0.00 / 0.00 | 1.21 / 0.62 | 1.64 / 1.22 | 47% exact, 97% within one step |
