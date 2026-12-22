"""Reproduce Fugu's transmission-time predictor (TTP) on the Puffer days the
bench already uses, and compare it with Fugu-lite's predictor.

Fugu (Yan et al., NSDI 2020) is the learned ABR of the Puffer project. Its
TTP is defined in StanfordSNR/puffer src/scripts/ttp.py (commit 24348bb,
read 2026-12-22); this module re-implements that design exactly where the
public data allows:

* input (62 numbers): for each of the 8 past chunks, TCP delivery rate, cwnd,
  packets in flight, min RTT, RTT, size (packets) and transmission time; the
  TCP state when the next chunk is sent (5 numbers); the candidate chunk size;
  missing history is padded with the nearest chunk, as ttp.py does;
* output: 21 bins of 0.5 s (bin 0 = [0, 0.25 s), last bin = 10 s and above);
* one model per lookahead step (5 models), 62 -> 64 -> 64 -> 21, ReLU,
  cross-entropy, Adam (lr 1e-4, weight decay 1e-4), batch 32, inputs
  standardised with the training mean and standard deviation.

Differences, forced by the setting:
* Puffer trains each day on up to 1 million rows sampled from the last 14
  days for 500 epochs; here it trains on two days (27-28 Sep 2025, sampled
  sessions) for a fixed small number of epochs and is tested on 29 Sep.
* ttp.py keeps only sessions whose congestion control matches the model's
  (it reads that from Puffer's experiment database); the public CSVs do not
  carry it, so all sessions are used.

    python -m abrbench.sota.fugu_ttp [--epochs 8]
"""

from __future__ import annotations

import argparse
import math
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from abrbench.learned.puffer import DATA, _keep, _rows

ROOT = Path(__file__).resolve().parents[2]
VIDEO_DURATION = 180180  # 90 kHz ticks per 2.002 s chunk
PKT = 1500
PAST, FUTURE, DIM_IN, BIN, BIN_MAX = 8, 5, 62, 0.5, 20


def sessions(day: str, share: float) -> dict:
    """(session, index, channel, expt) -> {video_ts: chunk dict}, following
    calculate_trans_times() in ttp.py (a session keeps only chunks whose
    video_ts continues the previous one)."""
    d, last = defaultdict(dict), {}
    for row in _rows(DATA / day / "video_sent.csv.gz"):
        t, sess, idx, expt, ch, vts, _fmt, size, _ssim, cwnd, inf, minrtt, rtt, rate = row[:14]
        if not _keep(sess, share):
            continue
        key, vts = (sess, idx, ch, expt), int(vts)
        if last.get(key) is not None and vts != last[key] + VIDEO_DURATION:
            continue
        last[key] = vts
        d[key][vts] = {"sent": int(t), "size": float(size) / PKT, "rate": float(rate or 0) / PKT,
                       "cwnd": float(cwnd or 0), "inf": float(inf or 0), "minrtt": float(minrtt or 0) / 1e6,
                       "rtt": float(rtt or 0) / 1e6}
    for t, sess, idx, expt, ch, vts, *_ in _rows(DATA / day / "video_acked.csv.gz"):
        key = (sess, idx, ch, expt)
        c = d.get(key, {}).get(int(vts)) if key in d else None
        if c is not None:
            c["trans"] = (int(t) - c["sent"]) / 1e9
    return d


def _tcp(c):
    return [c["rate"], c["cwnd"], c["inf"], c["minrtt"], c["rtt"]]


def rows(d: dict):
    """Port of append_past_chunks() + prepare_input_output(): per lookahead
    step, inputs (62), targets (s), and the harmonic-mean baseline prediction
    (size / harmonic mean of the past chunks' size / time, up to 5)."""
    out = [([], [], []) for _ in range(FUTURE)]
    for ds in d.values():
        for nts, nxt in ds.items():
            if "trans" not in nxt:
                continue
            past, i, padding = [], 1, None
            while i <= PAST:
                ts = nts - i * VIDEO_DURATION
                if ts in ds and "trans" in ds[ts]:
                    past = _tcp(ds[ts]) + [ds[ts]["size"], ds[ts]["trans"]] + past
                else:
                    near = ds[ts + VIDEO_DURATION]
                    padding = _tcp(near) + ([0, 0] if ts + VIDEO_DURATION == nts else [near["size"], near["trans"]])
                    break
                i += 1
            while i <= PAST:
                past = padding + past
                i += 1
            base = past + _tcp(nxt)
            # harmonic mean of the real past chunks (sizes in packets)
            tputs = [ds[nts - k * VIDEO_DURATION]["size"] / ds[nts - k * VIDEO_DURATION]["trans"]
                     for k in range(1, 6) if nts - k * VIDEO_DURATION in ds
                     and "trans" in ds[nts - k * VIDEO_DURATION] and ds[nts - k * VIDEO_DURATION]["trans"] > 0]
            hm = len(tputs) / sum(1 / x for x in tputs) if tputs else None
            for step in range(FUTURE):
                ts = nts + step * VIDEO_DURATION
                if ts in ds and "trans" in ds[ts]:
                    x, y, h = out[step]
                    x.append(base + [ds[ts]["size"]])
                    y.append(ds[ts]["trans"])
                    h.append(ds[ts]["size"] / hm if hm else np.nan)
    return [(np.array(x, dtype=np.float64), np.array(y), np.array(h)) for x, y, h in out]


def discretize(y):
    return np.clip(np.floor((y + 0.5 * BIN) / BIN).astype(int), 0, BIN_MAX)


CENTRES = np.array([0.25 * BIN] + [k * BIN for k in range(1, BIN_MAX + 1)])


def _train(args):
    step, xtr, ytr, xte, yte, hte, epochs, seed = args
    import torch
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    mean, std = xtr.mean(0), xtr.std(0)
    std[std == 0] = 1
    norm = lambda x: torch.from_numpy((x - mean) / std)
    model = torch.nn.Sequential(torch.nn.Linear(DIM_IN, 64), torch.nn.ReLU(), torch.nn.Linear(64, 64),
                                torch.nn.ReLU(), torch.nn.Linear(64, BIN_MAX + 1)).double()
    opt = torch.optim.Adam(model.parameters(), lr=1e-4, weight_decay=1e-4)
    loss_fn = torch.nn.CrossEntropyLoss()
    X, Y = norm(xtr), torch.from_numpy(discretize(ytr))
    for _ in range(epochs):
        perm = torch.from_numpy(rng.permutation(len(Y)))
        for i in range(0, len(perm), 32):
            b = perm[i:i + 32]
            loss = loss_fn(model(X[b]), Y[b])
            opt.zero_grad()
            loss.backward()
            opt.step()
    with torch.no_grad():
        logits = model(norm(xte))
        ce = loss_fn(logits, torch.from_numpy(discretize(yte))).item()
        p = torch.softmax(logits, 1).numpy()
    yb = discretize(yte)
    rel = lambda pred: float(np.nanmedian(np.abs(pred - yte) / np.maximum(yte, 0.05)))
    ok = ~np.isnan(hte)
    return step, {
        "n_train": len(ytr), "n_test": len(yte), "cross_entropy": ce,
        "bin_accuracy": float(np.mean(p.argmax(1) == yb)),
        "harmonic_bin_accuracy": float(np.mean(discretize(hte[ok]) == yb[ok])),
        "median_rel_error_expected": rel(p @ CENTRES),
        "median_rel_error_harmonic": rel(hte),
        "share_over_2s": float(np.mean(yte > 2.0)),
    }


def fugu_lite_lines(day: str) -> list[str]:
    """Fugu-lite's Puffer-trained predictors scored with TTP's bin accuracy
    on the bench's Puffer test set (data/puffer/test.npz, built from the same
    day with a different session share), next to the harmonic rule there."""
    from abrbench.learned.fugu import CENTRES as FL_CENTRES
    from abrbench.learned.nn import MLP
    test = DATA / "test.npz"
    models = [ROOT / "models" / "variants" / f"fugu_lite_{n}.npz" for n in ("puffer", "mixed")]
    if not test.exists() or not all(m.exists() for m in models):
        return []
    d = np.load(test)
    x, y = d["x"].astype(np.float64), d["y"]
    rel = lambda e: float(np.median(np.abs(e - y) / np.maximum(y, 0.05)))
    naive = np.expm1(x[:, 38])
    out = ["", f"Fugu-lite's predictors on the bench's Puffer test set ({day}, {len(y)} chunks, share 0.15; "
               "lookahead step 1 only), scored the same way:", "",
           "| Predictor | Bin accuracy (0.5 s bins) | Median error, expected time |", "|---|---|---|",
           f"| harmonic mean (same rows) | {np.mean(discretize(naive) == discretize(y)):.1%} | {rel(naive):.1%} |"]
    for m in models:
        z = MLP.load(m)(x)
        p = np.exp(z - z.max(1, keepdims=True))
        e = (p / p.sum(1, keepdims=True)) @ FL_CENTRES
        out.append(f"| {m.stem} | {np.mean(discretize(e) == discretize(y)):.1%} | {rel(e):.1%} |")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", nargs="+", default=["2025-09-27", "2025-09-28"])
    ap.add_argument("--test", default="2025-09-29")
    ap.add_argument("--share", type=float, default=0.03)
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "sota_fugu_ttp.md")
    a = ap.parse_args()
    t0 = time.time()
    tr = [rows(sessions(day, a.share)) for day in a.train]
    train = [tuple(np.concatenate([t[s][k] for t in tr]) for k in range(3)) for s in range(FUTURE)]
    test = rows(sessions(a.test, a.share))
    jobs = [(s, train[s][0], train[s][1], test[s][0], test[s][1], test[s][2], a.epochs, s) for s in range(FUTURE)]
    with ProcessPoolExecutor(FUTURE) as ex:
        res = dict(ex.map(_train, jobs))
    L = ["# Fugu's transmission-time predictor (TTP), reproduced", "",
         f"Design of StanfordSNR/puffer src/scripts/ttp.py (commit 24348bb): 62 inputs (8 past chunks x TCP "
         f"delivery rate, cwnd, in flight, min RTT, RTT, size, transmission time; TCP state at send; candidate "
         f"size), 21 bins of 0.5 s, one 64x64 model per lookahead step, Adam lr 1e-4, weight decay 1e-4, batch 32. "
         f"Trained on Puffer {', '.join(a.train)} and tested on {a.test} (share {a.share:g} of sessions, by "
         f"hash) for {a.epochs} epochs instead of Puffer's 500 on 14 days. Harmonic = chunk size / harmonic mean "
         f"of the past 5 chunks' throughput. Generated by abrbench/sota/fugu_ttp.py in {time.time() - t0:.0f} s.", "",
         "| Lookahead step | Train rows | Test rows | Cross-entropy | Bin accuracy, TTP | Bin accuracy, harmonic | "
         "Median error, TTP expected time | Median error, harmonic |", "|---|---|---|---|---|---|---|---|"]
    for s in range(FUTURE):
        r = res[s]
        L.append(f"| {s + 1} | {r['n_train']} | {r['n_test']} | {r['cross_entropy']:.3f} | {r['bin_accuracy']:.1%} | "
                 f"{r['harmonic_bin_accuracy']:.1%} | {r['median_rel_error_expected']:.1%} | "
                 f"{r['median_rel_error_harmonic']:.1%} |")
    L += ["", f"Share of test chunks taking over 2 s: {res[0]['share_over_2s']:.2%}."]
    L += fugu_lite_lines(a.test)
    a.out.write_text("\n".join(L) + "\n")
    print(a.out.read_text())


if __name__ == "__main__":
    main()
