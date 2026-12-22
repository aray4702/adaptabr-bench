"""Real network data from the Puffer project (Stanford) for the learned predictor.

Puffer streams live TV to real users and publishes, per day, every chunk it
sent (video_sent: send time, size, TCP state) and when the client
acknowledged it (video_acked). Download time = ack time - send time, the same
quantity Fugu's predictor learns. This module

* downloads chosen days (gzip, kept compressed) into data/puffer/<day>/;
* turns each stream's chunk sequence into predictor examples in the exact
  input format of abrbench/learned/fugu.py (8 past downloads: size, total
  time, first-byte time, log throughput; history length; playback mode;
  segment duration; candidate size; naive size / harmonic-mean estimate).
  Puffer pushes chunks without a request, so the first-byte time is
  approximated by the TCP RTT at send time, and the mode is live (2.002 s
  chunks);
* samples a fixed share of sessions (by hash) to bound memory.

    .venv/bin/python -m abrbench.learned.puffer fetch 2025-09-27 2025-09-28 2025-09-29
    .venv/bin/python -m abrbench.learned.puffer build 2025-09-29 --share 0.1 --out data/puffer/test.npz

The raw data is not redistributed (data/puffer/ is git-ignored). Source and
citation: https://puffer.stanford.edu/data-description/ and Yan et al.,
"Learning in situ: a randomized experiment in video streaming", NSDI 2020.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import urllib.request
from collections import defaultdict
from pathlib import Path

import numpy as np

from abrbench.learned.fugu import HIST, MODES
from abrbench.types import PlaybackMode

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "puffer"
BUCKET = "https://storage.googleapis.com/puffer-data-release"
CHUNK_S = 2.002


def day_dir(day: str) -> str:
    nxt = np.datetime64(day) + np.timedelta64(1, "D")
    return f"{day}T11_{nxt}T11"


def fetch(days: list[str]) -> None:
    for day in days:
        d = day_dir(day)
        out = DATA / day
        out.mkdir(parents=True, exist_ok=True)
        for kind in ("video_sent", "video_acked"):
            path = out / f"{kind}.csv.gz"
            if path.exists():
                continue
            req = urllib.request.Request(f"{BUCKET}/{d}/{kind}_{d}.csv", headers={"Accept-Encoding": "gzip"})
            tmp = path.with_suffix(".part")
            with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                while block := r.read(1 << 20):
                    f.write(block)
            with gzip.open(tmp) as g:  # must be a valid gzip CSV with the expected header
                head = g.readline().decode()
            if not head.startswith("time (ns GMT),session_id,index"):
                tmp.unlink()
                raise RuntimeError(f"unexpected content in {kind} for {day}")
            tmp.rename(path)
            print(f"{path.relative_to(ROOT)}: {path.stat().st_size / 2**20:.0f} MiB")


def _keep(session: str, share: float) -> bool:
    return int(hashlib.blake2b(session.encode(), digest_size=4).hexdigest(), 16) / 2**32 < share


def _rows(path: Path):
    with gzip.open(path, "rt", newline="") as f:
        r = csv.reader(f)
        next(r)
        yield from r


def streams(day: str, share: float) -> dict[tuple[str, str], list[tuple[float, int, float, float]]]:
    """(session, index) -> [(send time s, size bytes, rtt s, download time s)] in send order."""
    acked = {}
    for t, sess, idx, _e, _c, vts, *_ in _rows(DATA / day / "video_acked.csv.gz"):
        if _keep(sess, share):
            acked[(sess, idx, vts)] = int(t)
    out: dict[tuple[str, str], list] = defaultdict(list)
    for row in _rows(DATA / day / "video_sent.csv.gz"):
        t, sess, idx, _e, _c, vts, _fmt, size, _ssim, _cwnd, _inf, _minrtt, rtt = row[:13]
        if not _keep(sess, share):
            continue
        a = acked.get((sess, idx, vts))
        if a is None:
            continue
        dt = (a - int(t)) / 1e9
        if not 0 < dt < 120:
            continue
        out[(sess, idx)].append((int(t) / 1e9, int(size), int(rtt) / 1e6 if rtt else 0.05, dt))
    for v in out.values():
        v.sort()
    return out


def examples(seq: list[tuple[float, int, float, float]]) -> tuple[np.ndarray, np.ndarray]:
    """Predictor inputs and targets for every chunk after the first."""
    xs, ys = [], []
    mode = [float(PlaybackMode.LIVE == m) for m in MODES]
    for i in range(1, len(seq)):
        past = seq[max(0, i - HIST):i]
        rows = np.zeros((HIST, 4))
        thr_total = []
        for k, (_t, size, rtt, dt) in enumerate(reversed(past)):
            ttfb = min(rtt, dt * 0.9, 10.0)
            active = size * 8 / max(dt - ttfb, 1e-3)
            rows[k] = (size / 1e6, min(dt, 90.0), ttfb, np.log1p(active / 1e6))
        for _t, size, _rtt, dt in past[-5:]:
            thr_total.append(size * 8 / dt)
        harmonic = len(thr_total) / sum(1 / x for x in thr_total)
        size = seq[i][1]
        extra = [min(len(past), HIST) / HIST, *mode, CHUNK_S / 4]
        xs.append(np.concatenate([rows.ravel(), extra, [size / 1e6, np.log1p(size * 8 / harmonic)]]))
        ys.append(seq[i][3])
    return np.array(xs), np.array(ys)


def build(days: list[str], share: float, max_rows: int, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for day in days:
        for seq in streams(day, share).values():
            if len(seq) >= 2:
                x, y = examples(seq)
                xs.append(x)
                ys.append(y)
    x, y = np.concatenate(xs), np.concatenate(ys)
    if len(y) > max_rows:
        keep = np.random.default_rng(seed).choice(len(y), max_rows, replace=False)
        x, y = x[keep], y[keep]
    return x.astype(np.float32), y.astype(np.float32)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("days", nargs="+")
    b = sub.add_parser("build")
    b.add_argument("days", nargs="+")
    b.add_argument("--share", type=float, default=0.1, help="share of sessions to keep")
    b.add_argument("--max-rows", type=int, default=600_000)
    b.add_argument("--out", required=True)
    args = ap.parse_args()
    if args.cmd == "fetch":
        fetch(args.days)
    else:
        x, y = build(args.days, args.share, args.max_rows)
        np.savez_compressed(args.out, x=x, y=y)
        print(f"{args.out}: {len(y)} examples, median download time {np.median(y):.3f} s")


if __name__ == "__main__":
    main()
