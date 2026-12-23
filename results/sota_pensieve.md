# Pensieve benchmark: published schemes and ours

142 Norway 3G (HSDPA) test traces, Envivio video (48 x 4 s, 300-4300 kbps), Pensieve's simulator (ported line by line from Pensieve-PPO's fixed_env.py; replaying the published decisions reproduces every logged download time and reward exactly). QoE = mean per-chunk bitrate (Mbps) - 4.3 x stall (s) - |switch| (Mbps), first chunk excluded, averaged over traces (Pensieve-PPO's plot.py). Published = per-trace logs shipped with Pensieve-PPO (torch branch, commit a1b2579). +/- = 95% CI over traces.

| Rank | Scheme | Source | QoE | Bitrate (kbps) | Stall per session (s) | Switch per chunk (Mbps) |
|---|---|---|---|---|---|---|
| 1 | pensieve_ppo recipe, ours seed 2 (argmax) | ours | 1.008 +/- 0.099 | 1113 | 0.36 | 0.080 |
| 2 | pensieve_ppo recipe, ours seed 0 (argmax) | ours | 0.993 +/- 0.098 | 1104 | 0.26 | 0.095 |
| 3 | pensieve_ppo recipe, ours seed 1 (argmax) | ours | 0.988 +/- 0.097 | 1093 | 0.34 | 0.082 |
| 4 | pensieve_ppo recipe, ours seed 1 (sampled) | ours | 0.986 +/- 0.093 | 1098 | 0.29 | 0.093 |
| 5 | ppo: Pensieve-PPO pretrained model (godka), PPO instead of A3C | published | 0.986 +/- 0.095 | 1090 | 0.15 | 0.097 |
| 6 | cmc: Comyco (Huang et al., ACM MM 2019), imitation learning | published | 0.984 +/- 0.095 | 1059 | 0.27 | 0.056 |
| 7 | pensieve_ppo (sampled) | ours | 0.982 +/- 0.090 | 1091 | 0.17 | 0.101 |
| 8 | pensieve_ppo recipe, ours seed 0 (sampled) | ours | 0.979 +/- 0.096 | 1102 | 0.27 | 0.106 |
| 9 | pensieve_ppo recipe, ours seed 2 (sampled) | ours | 0.975 +/- 0.101 | 1115 | 0.57 | 0.095 |
| 10 | pensieve_ppo (argmax) | ours | 0.972 +/- 0.097 | 1085 | 0.31 | 0.091 |
| 11 | pensieve, trained on benchmark | ours | 0.941 +/- 0.089 | 1072 | 0.25 | 0.115 |
| 12 | robust_mpc, Pensieve's script (port) | ours | 0.933 +/- 0.101 | 1126 | 0.72 | 0.136 |
| 13 | rl: Pensieve (Mao et al., SIGCOMM 2017), original A3C model | published | 0.925 +/- 0.094 | 1074 | 0.39 | 0.120 |
| 14 | mpc: RobustMPC (Yin et al., SIGCOMM 2015), Pensieve's implementation | published | 0.925 +/- 0.100 | 1127 | 0.79 | 0.138 |
| 15 | pensieve_tuned, trained on benchmark | ours | 0.918 +/- 0.100 | 1093 | 0.57 | 0.130 |
| 16 | robust_mpc | ours | 0.911 +/- 0.103 | 1120 | 0.86 | 0.138 |
| 17 | netllm: NetLLM (Wu et al., SIGCOMM 2024), Llama2-7B adapted to ABR | published | 0.902 +/- 0.083 | 1005 | 0.47 | 0.076 |
| 18 | pensieve_tuned | ours | 0.868 +/- 0.105 | 1133 | 0.99 | 0.182 |
| 19 | hyb: HYB, throughput x buffer hybrid (as in Comyco / Pensieve-PPO) | published | 0.860 +/- 0.088 | 1074 | 0.15 | 0.207 |
| 20 | genet_test: Genet (Xia et al., SIGCOMM 2022), curriculum-trained RL | published | 0.855 +/- 0.104 | 1017 | 0.96 | 0.090 |
| 21 | quetra: QUETRA (Yadav et al., MMSys 2017), queueing-theory buffer rule | published | 0.850 +/- 0.083 | 1011 | 0.07 | 0.160 |
| 22 | bola: BOLA (Spiteri et al., INFOCOM 2016), Pensieve-PPO's revised version | published | 0.818 +/- 0.078 | 1063 | 0.15 | 0.238 |
| 23 | dashjs-dynamic | ours | 0.797 +/- 0.085 | 886 | 0.51 | 0.046 |
| 24 | fugu_lite_hedged | ours | 0.797 +/- 0.109 | 1151 | 1.86 | 0.193 |
| 25 | fugu_lite | ours | 0.784 +/- 0.108 | 1160 | 2.19 | 0.184 |
| 26 | exoplayer | ours | 0.720 +/- 0.070 | 767 | 0.09 | 0.039 |
| 27 | rb: rate-based (harmonic mean of the last 5 throughputs) | published | 0.710 +/- 0.101 | 947 | 1.78 | 0.078 |
| 28 | bola | ours | 0.708 +/- 0.096 | 1122 | 1.18 | 0.314 |
| 29 | throughput | ours | 0.698 +/- 0.078 | 807 | 0.49 | 0.066 |
| 30 | bb: BBA as in Pensieve's test scripts (buffer-based) | published | 0.639 +/- 0.107 | 1133 | 1.63 | 0.352 |
| 31 | bba-pensieve | ours | 0.639 +/- 0.107 | 1133 | 1.63 | 0.352 |
| 32 | shaka | ours | 0.635 +/- 0.078 | 744 | 0.53 | 0.060 |
| 33 | hlsjs | ours | 0.583 +/- 0.071 | 626 | 0.19 | 0.024 |
| 34 | pensieve | ours | 0.572 +/- 0.111 | 1145 | 2.59 | 0.345 |
| 35 | bba0 | ours | 0.372 +/- 0.157 | 1165 | 5.51 | 0.297 |

## Same design, published vs ours (per trace)

| Ours | Published | QoE ours | QoE published | Mean per-trace difference | Traces within 0.01 | Identical quality sequences |
|---|---|---|---|---|---|---|
| bba-pensieve | bb | 0.639 | 0.639 | +0.000 | 142/142 | 142/142 |
| throughput | rb | 0.698 | 0.710 | -0.012 | 9/142 | 2/142 |
| robust_mpc | mpc | 0.911 | 0.925 | -0.014 | 18/142 | 1/142 |
| robust_mpc, Pensieve's script (port) | mpc | 0.933 | 0.925 | +0.009 | 46/142 | 15/142 |
| bola | bola | 0.708 | 0.818 | -0.110 | 5/142 | 0/142 |
| pensieve | rl | 0.572 | 0.925 | -0.353 | 1/142 | 0/142 |
| pensieve_tuned | rl | 0.868 | 0.925 | -0.056 | 12/142 | 0/142 |
| pensieve, trained on benchmark | rl | 0.941 | 0.925 | +0.016 | 18/142 | 0/142 |
| pensieve_tuned, trained on benchmark | rl | 0.918 | 0.925 | -0.007 | 14/142 | 0/142 |
| pensieve_ppo (argmax) | ppo | 0.972 | 0.986 | -0.014 | 74/142 | 20/142 |
| pensieve_ppo (sampled) | ppo | 0.982 | 0.986 | -0.004 | 55/142 | 3/142 |
| pensieve_ppo recipe, ours seed 0 (argmax) | ppo | 0.993 | 0.986 | +0.007 | 16/142 | 0/142 |
| pensieve_ppo recipe, ours seed 0 (sampled) | ppo | 0.979 | 0.986 | -0.007 | 25/142 | 0/142 |
| pensieve_ppo recipe, ours seed 1 (argmax) | ppo | 0.988 | 0.986 | +0.002 | 22/142 | 0/142 |
| pensieve_ppo recipe, ours seed 1 (sampled) | ppo | 0.986 | 0.986 | +0.001 | 27/142 | 0/142 |
| pensieve_ppo recipe, ours seed 2 (argmax) | ppo | 1.008 | 0.986 | +0.023 | 19/142 | 0/142 |
| pensieve_ppo recipe, ours seed 2 (sampled) | ppo | 0.975 | 0.986 | -0.011 | 22/142 | 0/142 |
