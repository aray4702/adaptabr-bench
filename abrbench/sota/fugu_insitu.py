"""Fugu trained in situ on the packet-level testbed, as Puffer trains it.

    .venv/bin/python -m abrbench.packet.run --suite fugu-collect
    .venv/bin/python -m abrbench.sota.fugu_insitu --train     # needs PyTorch
    .venv/bin/python -m abrbench.packet.run --suite fugu-eval
    .venv/bin/python -m abrbench.sota.fugu_insitu --report

Collection: real TCP sessions of four algorithms on the in-distribution
network types (training seeds), with the server's TCP_INFO per chunk.
Training: ttp.py's five networks (one per lookahead step) on those chunks.
Evaluation: Fugu, RobustMPC, Fugu-lite and BBA on the packet sample networks
(test seeds), plus the TTP's accuracy on the chunks of the evaluation
sessions against a harmonic-mean estimate.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

import numpy as np

from abrbench.sota.fugu import HORIZON, MODEL, PKT, TTP, sending_time_probs, session_rows, target_bins, \
    tcp_features, train_ttp, ttp_inputs

ROOT = Path(__file__).resolve().parents[2]
COLLECT = ROOT / "results" / "fugu_insitu_collect.jsonl"
EVAL = ROOT / "results" / "fugu_insitu_eval.jsonl"
REPORT = ROOT / "results" / "fugu_insitu.md"
EVAL_R1 = ROOT / "results" / "fugu_insitu_eval_r1.jsonl"  # Fugu with the round-1 model
MODEL_R1 = ROOT / "models" / "sota" / "fugu_ttp_insitu_r1.npz"


def load(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            if "error" not in r:
                rows.append(r)
    return rows


def chunks_of(session: dict) -> list[dict] | None:
    """Per downloaded chunk: TCP_INFO at send start and end, size, transmission time."""
    tcp, segs = session.get("tcp"), session["segments"]
    if not tcp or len(tcp) != len(segs):
        return None
    return [{"tcp_send": send, "tcp_end": end, "size": seg[4], "trans": seg[2] + seg[3]}
            for (send, end), seg in zip(tcp, segs)]


def build_rows(sessions: list[dict]):
    per_step = [([], []) for _ in range(HORIZON)]
    used = 0
    for s in sessions:
        chunks = chunks_of(s)
        if not chunks:
            continue
        used += 1
        for step, (x, y) in enumerate(session_rows(chunks)):
            if len(y):
                per_step[step][0].append(x)
                per_step[step][1].append(y)
    return [(np.concatenate(x), np.concatenate(y)) for x, y in per_step], used


def train(collect: Path = COLLECT, out: Path = MODEL, epochs: int = 500, seed: int = 0) -> str:
    sessions = load(collect)
    rows, used = build_rows(sessions)
    weights = train_ttp(rows, epochs=epochs, seed=seed)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out, **weights)
    return (f"trained on {used} sessions ({len(rows[0][1])} chunks for step 0), "
            f"{epochs} epochs, seed {seed} -> {out}")


def harmonic_estimate(past: list[tuple[list[float], float, float]], size_bytes: float) -> float | None:
    rates = [size * PKT / trans for _, size, trans in past[-5:] if trans > 0]
    if not rates:
        return None
    hm = len(rates) / sum(1 / r for r in rates)
    return size_bytes / hm


def ttp_accuracy(sessions: list[dict], model: Path = MODEL) -> dict:
    """Step-0 prediction on every chunk of the given sessions: share of chunks
    whose 0.5 s bin is the most likely one (TTP) or the bin of the
    harmonic-mean estimate, and the mean absolute error of the expected time."""
    ttp = TTP(model)
    centres = np.array([0.125] + [0.5 * k for k in range(1, 21)])
    hit_t = hit_h = n = 0
    err_t, err_h = [], []
    for s in sessions:
        chunks = chunks_of(s)
        if not chunks:
            continue
        past = []
        for j, c in enumerate(chunks):
            cur = tcp_features(chunks[j - 1]["tcp_end"] if j else None)  # as in training and play
            raw = ttp.probs(0, ttp_inputs(past[-8:], cur, [c["size"]]))
            probs, _ = sending_time_probs(raw, [c["size"]])
            truth = int(target_bins(np.array([c["trans"]]))[0])
            est_h = harmonic_estimate(past, c["size"])
            if est_h is not None:
                n += 1
                hit_t += int(np.argmax(probs[0]) == truth)
                hit_h += int(target_bins(np.array([est_h]))[0] == truth)
                err_t.append(abs(float(probs[0] @ centres) - c["trans"]))
                err_h.append(abs(est_h - c["trans"]))
            past.append((tcp_features(c["tcp_send"]), c["size"] / PKT, c["trans"]))
    return {"chunks": n, "bin_ttp": hit_t / max(n, 1), "bin_hm": hit_h / max(n, 1),
            "mae_ttp": statistics.fmean(err_t) if err_t else float("nan"),
            "mae_hm": statistics.fmean(err_h) if err_h else float("nan")}


def report(path: Path = EVAL, out: Path = REPORT, collect: Path = COLLECT) -> str:
    from abrbench.scenarios import NETWORKS
    from abrbench.splits import IN_DISTRIBUTION
    from abrbench.stats import paired_difference

    rows = load(path)
    by = defaultdict(dict)  # (network, seed) -> algorithm -> row
    for r in rows:
        by[(r["network"], r["seed"])][r["algorithm"]] = r
    algos = ["fugu", "robust_mpc", "fugu_lite", "bba-pensieve"]
    nets = sorted({n for n, _ in by}, key=lambda n: (NETWORKS[n].category not in IN_DISTRIBUTION, n))
    lines = ["# Fugu trained in situ on the packet-level testbed", "",
             "Generated by `abrbench.sota.fugu_insitu`. Real TCP (HTTP/1.1, Cubic) through netem/tbf;",
             "Fugu's TTP uses the server's TCP_INFO, as in Puffer. QoE is the bench's linear QoE.", ""]
    if collect.exists():
        cs = load(collect)
        lines += [f"Training data: {sum(1 for s in cs if chunks_of(s))} sessions "
                  f"({sum(len(s['segments']) for s in cs if chunks_of(s))} chunks) on "
                  f"{len({s['network'] for s in cs})} in-distribution networks, training seeds.", ""]
    lines += ["## QoE per network (mean over seeds)", "",
              "| Network | Seen in training | " + " | ".join(algos) + " |",
              "|---|---|" + "---|" * len(algos)]
    for n in nets:
        cells = []
        for a in algos:
            v = [by[(n, s)][a]["qoe"] for (nn, s) in by if nn == n and a in by[(n, s)]]
            cells.append(f"{statistics.fmean(v):.2f}" if v else "–")
        seen = "yes" if NETWORKS[n].category in IN_DISTRIBUTION else "no"
        lines.append(f"| {n} | {seen} | " + " | ".join(cells) + " |")
    lines += ["", "## Fugu against the others (paired by network and seed)", "",
              "| Group | Against | Sessions | QoE difference (95% CI) | Stall s, Fugu vs other | Bitrate kbps, Fugu vs other |",
              "|---|---|---|---|---|---|"]
    for group, keep in (("seen", True), ("unseen", False), ("all", None)):
        keys = [k for k in by if keep is None or (NETWORKS[k[0]].category in IN_DISTRIBUTION) == keep]
        for other in algos[1:]:
            pairs = [(by[k]["fugu"], by[k][other]) for k in keys if "fugu" in by[k] and other in by[k]]
            if not pairs:
                continue
            d = paired_difference([a["qoe"] for a, _ in pairs], [b["qoe"] for _, b in pairs])
            st = (statistics.fmean(a["rebuffer_time_s"] for a, _ in pairs),
                  statistics.fmean(b["rebuffer_time_s"] for _, b in pairs))
            br = (statistics.fmean(a["avg_bitrate_kbps"] for a, _ in pairs),
                  statistics.fmean(b["avg_bitrate_kbps"] for _, b in pairs))
            lines.append(f"| {group} | {other} | {len(pairs)} | {d.mean:+.3f} ({d.lo:+.3f} to {d.hi:+.3f}) | "
                         f"{st[0]:.2f} vs {st[1]:.2f} | {br[0]:.0f} vs {br[1]:.0f} |")
    fb = [r.get("fallbacks", 0) for r in rows if r["algorithm"] == "fugu"]
    lines += ["", f"Fugu fell back to BBA {sum(fb)} times in {len(fb)} sessions.", ""]
    if EVAL_R1.exists():
        r1 = load(EVAL_R1)
        pairs = [(a, by[(a["network"], a["seed"])]["fugu"]) for a in r1
                 if "fugu" in by.get((a["network"], a["seed"]), {})]
        if pairs:
            d = paired_difference([b["qoe"] for _, b in pairs], [a["qoe"] for a, _ in pairs])
            lines += ["## Round 1 against round 2", "",
                      "Round 1 was trained only on sessions played by the four rule-based algorithms; round 2 adds",
                      "sessions played by the round-1 Fugu (Puffer retrains on its own deployment's data).", "",
                      "| Sessions | QoE round 1 | QoE round 2 | Difference, round 2 − round 1 (95% CI) | Stall s, round 1 vs round 2 |",
                      "|---|---|---|---|---|",
                      f"| {len(pairs)} | {statistics.fmean(a['qoe'] for a, _ in pairs):.2f} | "
                      f"{statistics.fmean(b['qoe'] for _, b in pairs):.2f} | {d.mean:+.3f} ({d.lo:+.3f} to {d.hi:+.3f}) | "
                      f"{statistics.fmean(a['rebuffer_time_s'] for a, _ in pairs):.2f} vs "
                      f"{statistics.fmean(b['rebuffer_time_s'] for _, b in pairs):.2f} |", "",
                      "Only round-1 sessions that ran without a host pause are paired (sessions hit by the Mac",
                      "sleeping were discarded).", ""]
    if MODEL.exists():
        lines += ["## TTP accuracy on the evaluation sessions (all algorithms' chunks, step 0)", "",
                  "| Networks | Model | Chunks | Right 0.5 s bin: TTP / harmonic mean | Mean abs. error (s): TTP / harmonic mean |",
                  "|---|---|---|---|---|"]
        for group, keep in (("seen", True), ("unseen", False)):
            ss = [r for r in rows if (NETWORKS[r["network"]].category in IN_DISTRIBUTION) == keep]
            for name, m in (("round 2", MODEL), ("round 1", MODEL_R1)):
                if not m.exists():
                    continue
                acc = ttp_accuracy(ss, m)
                lines.append(f"| {group} | {name} | {acc['chunks']} | {acc['bin_ttp']:.1%} / {acc['bin_hm']:.1%} | "
                             f"{acc['mae_ttp']:.3f} / {acc['mae_hm']:.3f} |")
        lines.append("")
    text = "\n".join(lines)
    out.write_text(text)
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--epochs", type=int, default=500)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    if args.train:
        print(train(epochs=args.epochs, seed=args.seed))
    if args.report:
        print(report())


if __name__ == "__main__":
    main()
