# Fugu-lite download-time predictor

Trained on 226003 downloads from the training split. Error is the median of |predicted − actual| / actual download time; the learned prediction is the mean of the predicted distribution, the baseline is segment size ÷ harmonic-mean throughput of the last 5 downloads (what RobustMPC uses, before its error discount). Best validation cross-entropy 1.0013.

| Set | Downloads | Cross-entropy | Median error, learned | Median error, harmonic mean |
|---|---|---|---|---|
| Validation (seen network categories) | 37287 | 1.001 | 9.5% | 13.5% |
| Out-of-distribution (unseen categories) | 30781 | 2.390 | 11.8% | 10.1% |
