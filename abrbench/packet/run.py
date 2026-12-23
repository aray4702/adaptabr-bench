"""Run the packet-level sample in Docker and compare it with the simulator.

    .venv/bin/python -m abrbench.packet.run [--parallel 8] [--seeds 0] [--only-compare]
    .venv/bin/python -m abrbench.packet.run --suite fugu-collect   # Fugu's in-situ training data
    .venv/bin/python -m abrbench.packet.run --suite fugu-eval      # after abrbench.sota.fugu_insitu --train

Builds the image in abrbench/packet/Dockerfile (Debian, iproute2, Python,
aioquic), runs abrbench.packet.emulate inside it with the repository mounted
read-only, appends sessions to results/packet_raw.jsonl (re-running resumes),
then writes results/packet_vs_sim.md and results/packet_vs_sim.png.
Needs Docker with a Linux kernel that has netem and tbf.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "abrbench-packet:1"

ALGOS = ["throughput", "bba-pensieve", "robust_mpc", "dashjs-dynamic", "fugu_lite", "pensieve"]
SAMPLE = {
    "http/1.1": ["markov", "step_drop", "outage_short", "loss_1pct", "loss_3pct", "loss_bursty", "reorder_5pct",
                 "rtt_200ms", "geo_satellite", "competing_flow", "bufferbloat"],
    "http/1.1-no-keepalive": ["markov", "loss_1pct", "geo_satellite"],
    "http/3": ["markov", "loss_1pct", "reorder_5pct", "geo_satellite"],
}


# Fugu (abrbench/sota/fugu.py) needs server TCP statistics, so it is trained
# and tested here, as Puffer trains it in situ: sessions of several algorithms
# on training networks (in-distribution categories, training seeds), then Fugu
# against the others on the http/1.1 sample above (test seeds).
FUGU_COLLECT_ALGOS = ["throughput", "bba-pensieve", "robust_mpc", "dashjs-dynamic"]
FUGU_COLLECT_SEEDS = 3
FUGU_EVAL_ALGOS = ["fugu", "robust_mpc", "fugu_lite", "bba-pensieve"]
FUGU_MODEL = "models/sota/fugu_ttp_insitu.npz"


def jobs(seeds: list[int], suite: str = "matrix", fugu_model: str = FUGU_MODEL) -> list[dict]:
    if suite == "fugu-collect-self":
        # Puffer retrains Fugu on data that includes Fugu's own sessions: the previous
        # day's model plays the training networks, and its sessions join the data.
        from abrbench.splits import seed_for, train_networks
        return [{"network": n, "protocol": "http/1.1", "algorithm": "fugu", "seed": seed_for(n, "train", k),
                 "fugu_model": fugu_model}
                for k in range(FUGU_COLLECT_SEEDS) for n in train_networks()]
    if suite == "fugu-collect":
        from abrbench.splits import seed_for, train_networks
        return [{"network": n, "protocol": "http/1.1", "algorithm": a, "seed": seed_for(n, "train", k)}
                for k in range(FUGU_COLLECT_SEEDS) for n in train_networks() for a in FUGU_COLLECT_ALGOS]
    if suite == "fugu-eval":
        return [{"network": n, "protocol": "http/1.1", "algorithm": a, "seed": s, "fugu_model": fugu_model}
                for s in seeds for n in SAMPLE["http/1.1"] for a in FUGU_EVAL_ALGOS]
    return [{"network": n, "protocol": p, "algorithm": a, "seed": s}
            for s in seeds for p, nets in SAMPLE.items() for n in nets for a in ALGOS]


DEFAULT_OUT = {"matrix": "results/packet_raw.jsonl", "fugu-collect": "results/fugu_insitu_collect.jsonl",
               "fugu-collect-self": "results/fugu_insitu_collect.jsonl",
               "fugu-eval": "results/fugu_insitu_eval.jsonl"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parallel", type=int, default=8)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0])
    ap.add_argument("--only-compare", action="store_true")
    ap.add_argument("--suite", choices=sorted(DEFAULT_OUT), default="matrix")
    ap.add_argument("--out", default=None)
    ap.add_argument("--fugu-model", default=FUGU_MODEL, help="model Fugu plays with (repository-relative)")
    args = ap.parse_args()
    if args.suite == "fugu-eval" and args.seeds == [0]:
        args.seeds = [0, 1]
    out = ROOT / (args.out or DEFAULT_OUT[args.suite])
    if not args.only_compare:
        subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(ROOT / "abrbench/packet")], check=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.touch()
        with tempfile.TemporaryDirectory(dir=ROOT / "results") as tmp:
            (Path(tmp) / "jobs.json").write_text(json.dumps(jobs(args.seeds, args.suite, args.fugu_model)))
            rel = Path(tmp).relative_to(ROOT)
            subprocess.run(["docker", "run", "--rm", "--privileged",
                            "-v", f"{ROOT}:/bench:ro", "-v", f"{out}:/out/raw.jsonl",
                            "-v", f"{tmp}:/jobs:ro", IMAGE,
                            "python", "-m", "abrbench.packet.emulate", "--jobs", "/jobs/jobs.json",
                            "--parallel", str(args.parallel), "--out", "/out/raw.jsonl"], check=True)
    if args.suite == "matrix":
        from abrbench.packet.compare import build_report
        print(build_report(out))
    elif args.suite == "fugu-eval":
        from abrbench.sota.fugu_insitu import report
        print(report(out))
    else:
        print(f"collected sessions in {out}; next: .venv/bin/python -m abrbench.sota.fugu_insitu --train")


if __name__ == "__main__":
    main()
