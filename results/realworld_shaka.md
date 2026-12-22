# Real-world check: Shaka Player in Chrome vs the simulator

Real Shaka Player v5.3.10 (https://cdn.jsdelivr.net/npm/shaka-player@latest/dist/shaka-player.compiled.js) with default settings plays the first 30 segments (120 s) of https://dash.akamaized.net/akamai/bbb_30fps/bbb_30fps.mpd in headless Google Chrome over the real internet; Chrome's DevTools throttling replays a bench bandwidth trace every 0.5 s and adds 80 ms per request. The simulator runs `shaka@1` on the same trace with the stream's real segment sizes, 80 ms RTT and the player's default buffer rule (10 s bufferingGoal; the player requests while the buffer is below it). Ladder: 254, 507, 760, 1013, 1255, 1884, 3134, 4953, 9915, 14932 kbps; 4 s segments.

| Trace | Run | Bitrate kbps real / sim | Switches real / sim | Stall s real / sim | Startup s real / sim | QoE real / sim | Same quality |
|---|---|---|---|---|---|---|---|
| markov | 0 | 1161 / 1054 | 10 / 7 | 0.00 / 2.59 | 1.45 / 1.00 | 0.69 / 0.34 | 30% exact, 83% within one step |
| step_drop | 0 | 1528 / 1575 | 3 / 3 | 0.00 / 7.06 | 1.65 / 0.73 | 1.11 / 0.29 | 47% exact, 97% within one step |
| oscillation | 0 | 1513 / 1553 | 11 / 7 | 0.00 / 0.00 | 1.70 / 0.99 | 1.03 / 1.25 | 37% exact, 83% within one step |
