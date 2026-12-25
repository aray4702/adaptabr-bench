# BBR with a shared bottleneck queue

Video downloads from the Cubic/BBR testbed sessions on the two networks where a bulk Cubic flow shares the bottleneck during on-windows. Share = segment throughput / link rate; TCP state = the video server's TCP_INFO as the segment finishes. Cwnd-limited rate = cwnd x MSS / RTT, as a share of the link.

| Network (queue) | Server | Bulk flow | Downloads | Share of link | Smoothed RTT | Min RTT | cwnd (packets) | cwnd-limited share |
|---|---|---|---|---|---|---|---|---|
| competing_flow (1 RTT) | cubic | on | 242 | 0.54 | 183 ms | 80 ms | 29 | 0.53 |
| competing_flow (1 RTT) | cubic | off | 526 | 0.97 | 165 ms | 80 ms | 48 | 0.97 |
| competing_flow (1 RTT) | bbr | on | 263 | 0.83 | 188 ms | 80 ms | 58 | 1.04 |
| competing_flow (1 RTT) | bbr | off | 505 | 0.96 | 175 ms | 80 ms | 72 | 1.28 |
| bufferbloat (400 ms) | cubic | on | 246 | 0.66 | 431 ms | 80 ms | 84 | 0.66 |
| bufferbloat (400 ms) | cubic | off | 522 | 0.97 | 411 ms | 80 ms | 119 | 0.98 |
| bufferbloat (400 ms) | bbr | on | 230 | 0.43 | 419 ms | 80 ms | 74 | 0.62 |
| bufferbloat (400 ms) | bbr | off | 538 | 0.97 | 237 ms | 80 ms | 76 | 0.98 |

| Network | Server | Sessions | Mean QoE | Mean bitrate (kbps) |
|---|---|---|---|---|
| competing_flow | cubic | 16 | +2.05 | 2479 |
| competing_flow | bbr | 16 | +2.32 | 2667 |
| bufferbloat | cubic | 16 | +2.19 | 2589 |
| bufferbloat | bbr | 16 | +1.83 | 2331 |
