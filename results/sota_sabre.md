# Sabre benchmark: the BOLA / DYNAMIC authors' simulator

Setup of Figure 11 "4G VOD" in Spiteri et al., MMSys 2018: 40 Belgian 4G logs, Big Buck Bunny 4K ladder (bbb4k.json, 3 s segments), 25 s buffer, -ao. Sabre commit 09b03bb. Sabre's metrics: time-average played bitrate, rebuffer ratio (stall time / play time), time-average bitrate change, and its score = log-utility - 5 x rebuffer per segment. +/- = 95% CI over traces.

| Scheme | Bitrate (kbps) | Rebuffer ratio | Bitrate change (kbps per segment) | Sabre score |
|---|---|---|---|---|
| BOLA (Sabre) | 20723 +/- 1946 | 0.0013 +/- 0.0024 | 934 | 2.845 +/- 0.114 |
| BOLA-E (Sabre) | 20477 +/- 1904 | 0.0015 +/- 0.0023 | 780 | 2.846 +/- 0.112 |
| THROUGHPUT (Sabre) | 17429 +/- 1587 | 0.0017 +/- 0.0026 | 1050 | 2.700 +/- 0.104 |
| DYNAMIC (Sabre) | 20853 +/- 1934 | 0.0019 +/- 0.0025 | 971 | 2.863 +/- 0.114 |
| BOLA (Sabre), no abandonment | 20708 +/- 1930 | 0.0020 +/- 0.0034 | 897 | 2.841 +/- 0.115 |
| DYNAMIC (Sabre), no abandonment | 20738 +/- 1927 | 0.0023 +/- 0.0035 | 844 | 2.852 +/- 0.115 |
| THROUGHPUT (Sabre), no abandonment | 16941 +/- 1615 | 0.0019 +/- 0.0032 | 1102 | 2.657 +/- 0.113 |
| bola (ours, in Sabre) | 27048 +/- 1661 | 0.0022 +/- 0.0036 | 4129 | 3.103 +/- 0.099 |
| bola (Sabre parameters) | 18658 +/- 1815 | 0.0019 +/- 0.0031 | 538 | 2.726 +/- 0.110 |
| dashjs-dynamic (ours, in Sabre) | 19282 +/- 1840 | 0.0018 +/- 0.0031 | 608 | 2.788 +/- 0.109 |
| throughput (ours, in Sabre) | 19354 +/- 1669 | 0.0020 +/- 0.0032 | 1362 | 2.775 +/- 0.106 |
| bba-pensieve (ours, in Sabre) | 27354 +/- 1693 | 0.0026 +/- 0.0037 | 4361 | 3.110 +/- 0.104 |
| robust_mpc (ours, in Sabre) | 27259 +/- 1749 | 0.0032 +/- 0.0039 | 1462 | 3.105 +/- 0.110 |
| fugu_lite (ours, in Sabre) | 6009 +/- 289 | 0.0014 +/- 0.0026 | 1890 | 1.550 +/- 0.071 |
| pensieve (ours, in Sabre) | 15043 +/- 330 | 0.0016 +/- 0.0031 | 611 | 2.647 +/- 0.043 |

## Same design, Sabre's vs ours (per trace)

| Ours | Sabre's | Bitrate ours / Sabre | Rebuffer ratio ours / Sabre | Traces within 2% bitrate |
|---|---|---|---|---|
| bola | BOLA (Sabre), no abandonment | 27048 / 20708 | 0.0022 / 0.0020 | 3/40 |
| bola (Sabre parameters) | BOLA (Sabre), no abandonment | 18658 / 20708 | 0.0019 / 0.0020 | 2/40 |
| dashjs-dynamic | DYNAMIC (Sabre), no abandonment | 19282 / 20738 | 0.0018 / 0.0023 | 8/40 |
| throughput | THROUGHPUT (Sabre), no abandonment | 19354 / 16941 | 0.0020 / 0.0019 | 2/40 |
