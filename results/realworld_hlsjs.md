# Real-world check: hls.js in Chrome vs the simulator

Real hls.js 1.7.5 (https://cdn.jsdelivr.net/npm/hls.js@1/dist/hls.min.js) with default settings plays the first 12 segments (120 s) of https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8 in headless Google Chrome over the real internet; Chrome's DevTools throttling replays a bench bandwidth trace every 0.5 s and adds 80 ms per request. The simulator runs `hlsjs@1` on the same trace with the stream's real segment sizes, 80 ms RTT and the player's default buffer rule (max(60 MB ÷ level bitrate, 30 s), at most 600 s; the player requests while the buffer is below it). Ladder: 246, 461, 836, 2149, 6222 kbps; 10 s segments.

| Trace | Run | Bitrate kbps real / sim | Switches real / sim | Stall s real / sim | Startup s real / sim | QoE real / sim | Same quality |
|---|---|---|---|---|---|---|---|
| markov | 0 | 2495 / 1086 | 4 / 2 | 0.00 / 11.97 | 3.80 / 2.66 | 0.25 / -4.41 | 50% exact, 92% within one step |
| step_drop | 0 | 2149 / 1930 | 0 / 2 | 0.00 / 0.00 | 3.72 / 1.77 | 0.81 / 1.08 | 83% exact, 100% within one step |
| oscillation | 0 | 1055 / 836 | 1 / 0 | 0.00 / 0.00 | 5.59 / 2.61 | -1.06 / -0.10 | 83% exact, 100% within one step |
