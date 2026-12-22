"""Train the Fugu-style download-time predictor.

    .venv/bin/python -m abrbench.learned.train_fugu [--per-case 6] [--epochs 30] [--seeds 0 1 2]

Data: sessions simulated on the training split (abrbench.splits), every
behaviour of every mode, played by four ABR policies so the predictor sees a
wide range of segment sizes and buffer states. Each finished download gives
one example: the history before it and the segment's size -> the time it
took. Samples stay in memory; only the model (models/fugu_lite.npz, ~70 KB)
and a short report (results/fugu_predictor.md) are written.

Needs PyTorch (training only; the model runs with NumPy).
"""

from __future__ import annotations

import argparse
import random
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from abrbench.algorithms import BBA, BBA0, RobustMPC, ThroughputRule
from abrbench.algorithms.base import ABRAlgorithm
from abrbench.learned.fugu import (CENTRES, N_BINS, _harmonic_bps, history_features, predictor_inputs,
                                   time_bin)
from abrbench.learned.nn import MODELS_DIR
from abrbench.scenarios import BEHAVIOURS, NETWORKS
from abrbench.sim.player import default_config, run_session
from abrbench.splits import ood_networks, seed_for, train_networks
from abrbench.types import Decision, Observation


class EpsilonRandom(ABRAlgorithm):
    name, version = "eps_random", "1"

    def __init__(self, inner: ABRAlgorithm, eps: float, seed: int) -> None:
        self.inner, self.eps, self.rng = inner, eps, random.Random(seed)

    def reset(self) -> None:
        self.inner.reset()

    def decide(self, obs: Observation) -> Decision:
        d = self.inner.decide(obs)
        if self.rng.random() < self.eps:
            return Decision(self.rng.randrange(len(obs.bitrates_bps)))
        return d


class Recorder(ABRAlgorithm):
    """Wraps a policy and records the predictor input for each chosen segment."""

    name, version = "recorder", "1"

    def __init__(self, inner: ABRAlgorithm) -> None:
        self.inner = inner
        self.rows: list[tuple[float, np.ndarray]] = []

    def reset(self) -> None:
        self.inner.reset()

    def decide(self, obs: Observation) -> Decision:
        d = self.inner.decide(obs)
        size = obs.segment_size(0, d.quality)
        if obs.upcoming_sizes:
            size = obs.upcoming_sizes[0][d.quality]
        x = predictor_inputs(history_features(obs), np.array([size]), _harmonic_bps(obs))[0]
        self.rows.append((obs.now_s, x))
        return d


def policies(seed: int) -> list[ABRAlgorithm]:
    return [RobustMPC(), BBA(), ThroughputRule(), EpsilonRandom(BBA0(), 0.3, seed)]


def collect(task: tuple[str, object, str, int]) -> tuple[np.ndarray, np.ndarray]:
    network_name, mode_beh, split, k = task
    seed = seed_for(network_name, split, k)
    content, events, overrides = BEHAVIOURS[mode_beh].build(seed)
    network = NETWORKS[network_name].build(seed)
    config = default_config(content.mode, content.videos[0].segment_duration_s, **overrides)
    xs, ys = [], []
    for pol in policies(seed):
        rec = Recorder(pol)
        log = run_session(rec, content, network, config=config, events=events, seed=seed)
        done = {round(s.request_time_s, 9): s.ttfb_s + s.transfer_time_s for s in log.segments if not s.aborted}
        for t, x in rec.rows:
            y = done.get(round(t, 9))
            if y is not None:
                xs.append(x)
                ys.append(y)
    return np.array(xs).reshape(-1, xs[0].shape[0] if xs else 0), np.array(ys)


def dataset(networks: list[str], split: str, per_case: int, workers: int) -> tuple[np.ndarray, np.ndarray]:
    tasks = [(n, mb, split, k) for n in networks for mb in BEHAVIOURS for k in range(per_case)]
    with ProcessPoolExecutor(workers) as ex:
        parts = [p for p in ex.map(collect, tasks, chunksize=4) if len(p[1])]
    return np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts])


def evaluate(model, mean, std, x: np.ndarray, y: np.ndarray) -> dict[str, float]:
    import torch
    with torch.no_grad():
        logits = model(torch.tensor((x - mean) / std, dtype=torch.float32))
        ce = torch.nn.functional.cross_entropy(logits, torch.tensor([time_bin(v) for v in y])).item()
        p = torch.softmax(logits, dim=1).numpy()
    expected = p @ CENTRES
    naive = np.expm1(x[:, -1])  # size / harmonic-mean throughput
    rel = lambda pred: float(np.median(np.abs(pred - y) / np.maximum(y, 0.05)))
    return {"n": len(y), "cross_entropy": ce, "median_rel_error_learned": rel(expected),
            "median_rel_error_harmonic": rel(naive)}


def train_one(seed, xtr, ytr, xva, yva, epochs):
    """Train one predictor; the seed sets initial weights and batch order."""
    import torch
    torch.manual_seed(seed)
    np.random.seed(seed)
    mean, std = xtr.mean(0), xtr.std(0) + 1e-6
    d = xtr.shape[1]
    model = torch.nn.Sequential(torch.nn.Linear(d, 128), torch.nn.ReLU(), torch.nn.Linear(128, 128),
                                torch.nn.ReLU(), torch.nn.Linear(128, N_BINS))
    opt = torch.optim.Adam(model.parameters(), lr=1e-3)
    xt = torch.tensor((xtr - mean) / std, dtype=torch.float32)
    yt = torch.tensor([time_bin(v) for v in ytr])
    best, best_state, patience = float("inf"), None, 0
    for epoch in range(epochs):
        model.train()
        perm = torch.randperm(len(yt))
        for i in range(0, len(perm), 512):
            b = perm[i:i + 512]
            loss = torch.nn.functional.cross_entropy(model(xt[b]), yt[b])
            opt.zero_grad()
            loss.backward()
            opt.step()
        model.eval()
        val = evaluate(model, mean, std, xva, yva)["cross_entropy"]
        print(f"seed {seed}  epoch {epoch + 1:2d}  val cross-entropy {val:.4f}")
        if val < best - 1e-4:
            best, patience = val, 0
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            patience += 1
            if patience >= 4:
                break
    model.load_state_dict(best_state)
    linears = [m for m in model if isinstance(m, torch.nn.Linear)]
    params = {"mean": mean.astype(np.float32), "std": std.astype(np.float32)}
    for i, lin in enumerate(linears):
        params[f"W{i}"] = lin.weight.detach().numpy().T.astype(np.float32)
        params[f"b{i}"] = lin.bias.detach().numpy().astype(np.float32)
    return model, mean, std, best, params


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--per-case", type=int, default=6, help="training instances per network x behaviour")
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0],
                    help="training seeds; the data is generated once and shared")
    ap.add_argument("--out", default=None,
                    help="model path; default models/fugu_lite.npz for one seed, "
                         "models/seeds/fugu_lite_s<seed>.npz for several")
    ap.add_argument("--report", default=None,
                    help="default results/fugu_predictor.md (one seed) or results/fugu_predictor_seeds.md")
    args = ap.parse_args()
    multi = len(args.seeds) > 1

    t0 = time.time()
    xtr, ytr = dataset(train_networks(), "train", args.per_case, args.workers)
    xva, yva = dataset(train_networks(), "val", 1, args.workers)
    xood, yood = dataset(ood_networks(), "val", 1, args.workers)
    print(f"samples: train {len(ytr)}, val {len(yva)}, OOD val {len(yood)} ({time.time() - t0:.0f} s)")

    results = []
    for seed in args.seeds:
        model, mean, std, best, params = train_one(seed, xtr, ytr, xva, yva, args.epochs)
        out = Path(args.out or (MODELS_DIR / "seeds" / f"fugu_lite_s{seed}.npz" if multi
                                else MODELS_DIR / "fugu_lite.npz"))
        out.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(out, **params)
        results.append((seed, best, evaluate(model, mean, std, xva, yva), evaluate(model, mean, std, xood, yood)))
        print(f"Model: {out} ({out.stat().st_size / 1024:.0f} KB)")

    intro = (f"Trained on {len(ytr)} downloads from the training split. Error is the median of "
             "|predicted − actual| / actual download time; the learned prediction is the mean of the predicted "
             "distribution, the baseline is segment size ÷ harmonic-mean throughput of the last 5 downloads "
             "(what RobustMPC uses, before its error discount).")
    if not multi:
        seed, best, va, ood = results[0]
        lines = ["# Fugu-lite download-time predictor", "", intro + f" Best validation cross-entropy {best:.4f}.",
                 "", "| Set | Downloads | Cross-entropy | Median error, learned | Median error, harmonic mean |",
                 "|---|---|---|---|---|"]
        for name, r in (("Validation (seen network categories)", va), ("Out-of-distribution (unseen categories)", ood)):
            lines.append(f"| {name} | {r['n']} | {r['cross_entropy']:.3f} | {r['median_rel_error_learned']:.1%} | "
                         f"{r['median_rel_error_harmonic']:.1%} |")
    else:
        lines = ["# Fugu-lite download-time predictor: training seeds", "",
                 intro + " Same data for every seed; the seed sets initial weights and batch order.", "",
                 "| Seed | Val cross-entropy | Median error, seen | Median error, unseen |", "|---|---|---|---|"]
        for seed, best, va, ood in results:
            lines.append(f"| {seed} | {best:.4f} | {va['median_rel_error_learned']:.1%} | "
                         f"{ood['median_rel_error_learned']:.1%} |")
        va0, ood0 = results[0][2], results[0][3]
        lines += ["", f"Harmonic-mean baseline: {va0['median_rel_error_harmonic']:.1%} seen, "
                      f"{ood0['median_rel_error_harmonic']:.1%} unseen."]
    report = Path(args.report or ("results/fugu_predictor_seeds.md" if multi else "results/fugu_predictor.md"))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\n{time.time() - t0:.0f} s total")


if __name__ == "__main__":
    main()
