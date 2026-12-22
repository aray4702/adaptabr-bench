# Fugu-lite download-time predictor: training seeds

Trained on 226723 downloads from the training split. Error is the median of |predicted − actual| / actual download time; the learned prediction is the mean of the predicted distribution, the baseline is segment size ÷ harmonic-mean throughput of the last 5 downloads (what RobustMPC uses, before its error discount). Same data for every seed; the seed sets initial weights and batch order.

| Seed | Val cross-entropy | Median error, seen | Median error, unseen |
|---|---|---|---|
| 0 | 1.0195 | 9.8% | 11.1% |
| 1 | 1.0123 | 8.9% | 10.9% |
| 2 | 1.0246 | 9.6% | 11.9% |
| 3 | 1.0219 | 11.5% | 13.0% |
| 4 | 1.0135 | 9.3% | 10.1% |

Harmonic-mean baseline: 13.2% seen, 10.3% unseen.
