"""Train / validation / test / out-of-distribution split for learned algorithms.

Learned algorithms are trained only on *training* instances, tuned on
*validation* instances, and reported on the test matrix (abrbench.matrix,
seeds 0-2), which uses neither.

* Network categories seen in training ("in-distribution"): dynamic bandwidth,
  congestion, outages and RTT. Training and validation draw new instances of
  these scenarios (other seeds, so other bandwidth series, videos and event
  times).
* Categories never seen in training ("out-of-distribution", OOD): loss,
  reordering, long RTT (satellite, long haul), handover and combined. The test
  matrix reports them separately, to show how a learned policy generalises.
* Real 4G logs are split by log, not by seed: the matrix maps seed s to log
  (7s + 3) mod 40, so the logs of seeds 0-5 are test logs, those of seeds 6-9
  validation logs, and the other 30 are training logs.
* CDN conditions and protocol setups are not in training either: training
  uses the default CDN (all hits) and HTTP/1.1.
"""

from __future__ import annotations

from abrbench.scenarios import NETWORKS, _real_traces

IN_DISTRIBUTION = ("dynamic", "congestion", "outage", "rtt")
OUT_OF_DISTRIBUTION = ("loss", "reorder", "long_rtt", "handover", "combined")

TRAIN_SEEDS = range(1000, 100000)
VAL_SEEDS = range(500, 1000)
TEST_SEEDS = range(0, 3)  # the matrix


def _real_index(seed: int, n: int) -> int:
    return (seed * 7 + 3) % n


def real_log_split(n: int = 40) -> dict[str, set[int]]:
    test = {_real_index(s, n) for s in range(0, 6)}
    val = {_real_index(s, n) for s in range(6, 10)}
    return {"test": test, "val": val, "train": set(range(n)) - test - val}


def train_networks() -> list[str]:
    have_real = bool(_real_traces())
    return [n for n, sc in NETWORKS.items()
            if sc.category in IN_DISTRIBUTION and (have_real or n != "real_4g")]


def ood_networks() -> list[str]:
    return [n for n, sc in NETWORKS.items() if sc.category in OUT_OF_DISTRIBUTION]


def seed_for(network: str, split: str, k: int) -> int:
    """The k-th seed of a split for a network. For real_4g, only seeds whose
    log belongs to the split are used."""
    base = {"train": TRAIN_SEEDS, "val": VAL_SEEDS}[split]
    if network != "real_4g":
        return base[k % len(base)]
    n = len(_real_traces())
    allowed = real_log_split(n)[split]
    found = 0
    for s in base:
        if _real_index(s, n) in allowed:
            if found == k:
                return s
            found += 1
    raise ValueError("ran out of seeds")
