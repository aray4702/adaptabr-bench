# Fugu-lite download-time predictor: training seeds

Trained on 226003 downloads from the training split. Error is the median of |predicted − actual| / actual download time; the learned prediction is the mean of the predicted distribution, the baseline is segment size ÷ harmonic-mean throughput of the last 5 downloads (what RobustMPC uses, before its error discount). Same data for every seed; the seed sets initial weights and batch order.

| Seed | Val cross-entropy | Median error, seen | Median error, unseen |
|---|---|---|---|
| 0 | 1.0013 | 9.5% | 11.8% |
| 1 | 1.0026 | 10.8% | 13.9% |
| 2 | 1.0053 | 10.4% | 13.8% |
| 3 | 1.0177 | 9.8% | 12.6% |
| 4 | 1.0089 | 9.6% | 13.9% |

Harmonic-mean baseline: 13.5% seen, 10.1% unseen.
