# Real-world check: Shaka Player in Chrome vs the simulator

Real Shaka Player v5.3.10 (https://cdn.jsdelivr.net/npm/shaka-player@latest/dist/shaka-player.compiled.js) with default settings plays the first 30 segments (120 s) of https://dash.akamaized.net/akamai/bbb_30fps/bbb_30fps.mpd in headless Google Chrome over the real internet; Chrome's DevTools throttling replays a bench bandwidth trace every 0.5 s and adds 80 ms per request. The simulator runs `shaka@2` on the same trace with the stream's real segment sizes, 80 ms RTT and the player's default buffer rule (10 s bufferingGoal; the player requests while the buffer is below it). Ladder: 254, 507, 760, 1013, 1255, 1884, 3134, 4953, 9915, 14932 kbps; 4 s segments.

| Trace | Run | Bitrate kbps real / sim | Switches real / sim | Stall s real / sim | Startup s real / sim | QoE real / sim | Same quality |
|---|---|---|---|---|---|---|---|
| markov | 0 | 1161 / 873 | 10 / 11 | 0.00 / 0.52 | 1.45 / 1.06 | 0.69 / 0.42 | 53% exact, 80% within one step |
| step_drop | 0 | 1528 / 1512 | 3 / 4 | 0.00 / 1.59 | 1.65 / 0.82 | 1.11 / 1.00 | 43% exact, 93% within one step |
| oscillation | 0 | 1513 / 1448 | 11 / 8 | 0.00 / 0.00 | 1.70 / 1.05 | 1.03 / 1.13 | 40% exact, 97% within one step |
