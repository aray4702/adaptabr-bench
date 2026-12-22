"""Fugu-lite predictor experiments: tuning, per-step model, real (Puffer) data.

    .venv/bin/python -m abrbench.learned.predictor_study [--workers 8]

1. Hyperparameter grid (hidden width x learning rate), chosen by
   cross-entropy on the simulator validation split (seen network categories).
2. A per-step model: the lookahead step (1-5) is an extra one-hot input and
   the training data includes the downloads 1-4 steps after each decision,
   closer to Fugu's one predictor per step.
3. Real network data: a model trained on Puffer downloads only, and one
   trained on simulator + Puffer downloads (Puffer subsampled to the size of
   the simulator set).

Every model is scored on three test sets: simulator validation (seen
categories), simulator out-of-distribution (unseen categories) and a held-out
day of Puffer downloads (data/puffer/test.npz, built by
abrbench.learned.puffer). Models go to models/variants/; the report to
results/fugu_variants.md. Needs PyTorch.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np

from abrbench.learned.nn import MODELS_DIR
from abrbench.learned.train_fugu import dataset, evaluate, train_one
from abrbench.splits import ood_networks, train_networks

ROOT = Path(__file__).resolve().parents[2]
VARIANTS = MODELS_DIR / "variants"
GRID = [(h, lr) for h in (64, 128, 256) for lr in (3e-4, 1e-3, 3e-3)]


def scores(model, mean, std, sets) -> dict:
    return {name: evaluate(model, mean, std, x, y) for name, (x, y) in sets.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--per-case", type=int, default=6)
    ap.add_argument("--epochs", type=int, default=30)
    args = ap.parse_args()
    t0 = time.time()
    VARIANTS.mkdir(parents=True, exist_ok=True)

    xtr, ytr = dataset(train_networks(), "train", args.per_case, args.workers)
    xva, yva = dataset(train_networks(), "val", 1, args.workers)
    xood, yood = dataset(ood_networks(), "val", 1, args.workers)
    pz = np.load(ROOT / "data/puffer/train.npz")
    pt = np.load(ROOT / "data/puffer/test.npz")
    xpu, ypu = pz["x"].astype(np.float64), pz["y"].astype(np.float64)
    xpt, ypt = pt["x"].astype(np.float64), pt["y"].astype(np.float64)
    sets = {"sim seen": (xva, yva), "sim unseen": (xood, yood), "Puffer test day": (xpt, ypt)}
    print(f"data: sim train {len(ytr)}, val {len(yva)}, OOD {len(yood)}; Puffer train {len(ypu)}, "
          f"test {len(ypt)} ({time.time() - t0:.0f} s)", flush=True)

    rows = []  # (name, description, val CE used for selection, scores)

    # 1. grid
    grid = []
    for h, lr in GRID:
        model, mean, std, best, params = train_one(0, xtr, ytr, xva, yva, args.epochs, hidden=h, lr=lr)
        sc = scores(model, mean, std, sets)
        grid.append((h, lr, best, sc, params))
        print(f"grid hidden {h} lr {lr:g}: val CE {best:.4f}", flush=True)
    h, lr, best, sc, params = min(grid, key=lambda g: g[2])
    np.savez_compressed(VARIANTS / "fugu_lite_tuned.npz", **params)

    # 2. per-step (default width and rate)
    xs, ys = dataset(train_networks(), "train", args.per_case, args.workers, per_step=True)
    xsv, ysv = dataset(train_networks(), "val", 1, args.workers, per_step=True)
    model, mean, std, best_ps, params = train_one(0, xs, ys, xsv, ysv, args.epochs)
    np.savez_compressed(VARIANTS / "fugu_lite_perstep.npz", **params)
    step0 = lambda x: np.hstack([x, np.tile(np.eye(5)[0], (len(x), 1))])  # score as a step-1 prediction
    ps_scores = scores(model, mean, std, {k: (step0(x), y) for k, (x, y) in sets.items()})
    xso, yso = dataset(ood_networks(), "val", 1, args.workers, per_step=True)
    later = {"sim seen, steps 2-5": (xsv[xsv[:, -5] == 0], ysv[xsv[:, -5] == 0]),
             "sim unseen, steps 2-5": (xso[xso[:, -5] == 0], yso[xso[:, -5] == 0])}
    ps_later = scores(model, mean, std, later)
    # the single-step model on the same later-step examples (step input dropped)
    base_model, bmean, bstd, _, _ = train_one(0, xtr, ytr, xva, yva, args.epochs)
    base_later = scores(base_model, bmean, bstd, {k: (x[:, :-5], y) for k, (x, y) in later.items()})

    # 3. real data
    rng = np.random.default_rng(0)
    hold = rng.random(len(ypu)) < 0.1
    model, mean, std, best_pu, params = train_one(0, xpu[~hold], ypu[~hold], xpu[hold], ypu[hold], args.epochs)
    np.savez_compressed(VARIANTS / "fugu_lite_puffer.npz", **params)
    pu_scores = scores(model, mean, std, sets)
    k = min(len(ypu), len(ytr))
    pick = rng.choice(len(ypu), k, replace=False)
    xm, ym = np.vstack([xtr, xpu[pick]]), np.concatenate([ytr, ypu[pick]])
    xmv, ymv = np.vstack([xva, xpu[hold][:len(yva)]]), np.concatenate([yva, ypu[hold][:len(yva)]])
    model, mean, std, best_mx, params = train_one(0, xm, ym, xmv, ymv, args.epochs)
    np.savez_compressed(VARIANTS / "fugu_lite_mixed.npz", **params)
    mx_scores = scores(model, mean, std, sets)

    base = next(g for g in grid if g[0] == 128 and g[1] == 1e-3)
    L = ["# Fugu-lite predictor variants", "",
         "Median relative error of the predicted mean download time (lower is better); harmonic = segment size ÷ "
         "harmonic-mean throughput of the last 5 downloads (RobustMPC's estimate before its error discount). "
         "Puffer test day = real downloads from a day not used for training "
         f"({len(ypt)} chunks); Puffer is live TV with 2 s chunks, so for the simulator-trained models it is "
         f"out of distribution in network, content and segment length. Generated by "
         f"abrbench/learned/predictor_study.py in {time.time() - t0:.0f} s.", "",
         "## Hyperparameter grid (simulator data, seed 0)", "",
         "| Hidden | Learning rate | Val cross-entropy | Seen | Unseen | Puffer test day |", "|---|---|---|---|---|---|"]
    for gh, glr, gb, gs, _ in grid:
        mark = " (chosen)" if (gh, glr) == (h, lr) else (" (published)" if (gh, glr) == (128, 1e-3) else "")
        L.append(f"| {gh}{mark} | {glr:g} | {gb:.4f} | {gs['sim seen']['median_rel_error_learned']:.1%} | "
                 f"{gs['sim unseen']['median_rel_error_learned']:.1%} | {gs['Puffer test day']['median_rel_error_learned']:.1%} |")
    hb = base[3]
    L += ["", f"Harmonic-mean baseline: seen {hb['sim seen']['median_rel_error_harmonic']:.1%}, unseen "
              f"{hb['sim unseen']['median_rel_error_harmonic']:.1%}, Puffer test day "
              f"{hb['Puffer test day']['median_rel_error_harmonic']:.1%}.", "",
          "## Training data and per-step model", "",
          "| Model | Trained on | Seen | Unseen | Puffer test day |", "|---|---|---|---|---|"]
    for name, desc, sc_ in (("published (128, 1e-3)", "simulator", base[3]), ("tuned", "simulator", sc),
                            ("per-step", "simulator, steps 1-5", ps_scores),
                            ("Puffer", "Puffer days 1-2 only", pu_scores),
                            ("mixed", "simulator + Puffer (equal size)", mx_scores)):
        L.append(f"| {name} | {desc} | {sc_['sim seen']['median_rel_error_learned']:.1%} | "
                 f"{sc_['sim unseen']['median_rel_error_learned']:.1%} | "
                 f"{sc_['Puffer test day']['median_rel_error_learned']:.1%} |")
    L += ["", "Per-step model on the later lookahead steps (2-5), where Fugu-lite's single model reuses its "
              "next-download prediction:", "",
          "| Set | Per-step model | Single-step model | Harmonic |", "|---|---|---|---|"]
    for name in later:
        L.append(f"| {name} | {ps_later[name]['median_rel_error_learned']:.1%} | "
                 f"{base_later[name]['median_rel_error_learned']:.1%} | {ps_later[name]['median_rel_error_harmonic']:.1%} |")
    (ROOT / "results/fugu_variants.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
