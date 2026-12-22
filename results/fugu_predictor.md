# Fugu-lite download-time predictor

Trained on 226723 downloads from the training split; best validation cross-entropy 1.0195. Error is the median of |predicted − actual| / actual download time; the learned prediction is the mean of the predicted distribution, the baseline is segment size ÷ harmonic-mean throughput of the last 5 downloads (what RobustMPC uses, before its error discount).

| Set | Downloads | Cross-entropy | Median error, learned | Median error, harmonic mean |
|---|---|---|---|---|
| Validation (seen network categories) | 37348 | 1.020 | 9.8% | 13.2% |
| Out-of-distribution (unseen categories) | 30346 | 1.551 | 11.1% | 10.3% |
