# RobustMPC: our implementation vs Pensieve's published log

Teacher forcing: every decision is made from the published session's own history (the published choices are played), so one different choice does not change the states that follow. 142 test traces, 47 decisions each.

| Implementation | Same quality as the log | Most misses at chunk |
|---|---|---|
| robust_mpc (ours) | 88.0% | 1 (71), 47 (56), 2 (50), 4 (31) |
| script port, first-best tie, no phantom chunk, memory reset per video | 87.5% | 1 (71), 2 (50), 47 (47), 4 (31) |
| + last-best tie | 92.4% | 1 (71), 2 (45), 47 (44), 4 (35) |
| + phantom 49th chunk near the end | 93.7% | 1 (71), 2 (45), 4 (35), 3 (27) |
| + error memory carried across videos (the script) | 94.8% | 1 (27), 2 (25), 4 (21), 3 (20) |

Carried-over memory: the published run's trace order is unknown. Over the first 5 decisions of every trace, the script matches 73.9% with no memory carried in, and 98.7% with the memory left by the best-fitting other test trace (an upper bound: one predecessor is picked per trace).
