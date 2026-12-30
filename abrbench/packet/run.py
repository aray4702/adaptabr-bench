"""Run the packet-level sample in Docker and compare it with the simulator.

    .venv/bin/python -m abrbench.packet.run [--parallel 8] [--seeds 0] [--only-compare]
    .venv/bin/python -m abrbench.packet.run --suite fugu-collect   # Fugu's in-situ training data
    .venv/bin/python -m abrbench.packet.run --suite fugu-eval      # after abrbench.sota.fugu_insitu --train
    .venv/bin/python -m abrbench.packet.run --suite bbr --runner lima   # Cubic vs BBR; needs the Lima VM
    .venv/bin/python -m abrbench.packet.run --suite extra --runner lima     # held-out: seed 1, new networks
    .venv/bin/python -m abrbench.packet.run --suite cdn --runner lima       # CDN misses, slow origin, overload
    .venv/bin/python -m abrbench.packet.run --suite bbr-extra --runner lima # BBR: seed 1, GEO + loss
    .venv/bin/python -m abrbench.packet.run --suite control --runner lima   # PIA, L2A, LoL+; low-latency live
    .venv/bin/python -m abrbench.packet.run --suite evidence --runner lima  # what was simulator only (see below)

`--runner lima` runs the same orchestrator in the Lima VM described by
abrbench/packet/lima-bbr.yaml (Ubuntu 24.04, whose kernel has BBR; Docker
Desktop's kernel does not), with the repository mounted read-only.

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
# The BBR check adds the other two buffer-based rules, to see how buffer-based ABR responds to BBR.
BBR_ALGOS = ["throughput", "bba-pensieve", "robust_mpc", "dashjs-dynamic", "fugu_lite", "pensieve", "bba0", "bola"]
LIMA_VM = "abrbench-bbr"
LIMA_DIR = "/var/tmp/abrbench"

ALGOS = ["throughput", "bba-pensieve", "robust_mpc", "dashjs-dynamic", "fugu_lite", "pensieve"]
SAMPLE = {
    "http/1.1": ["markov", "step_drop", "outage_short", "loss_1pct", "loss_3pct", "loss_bursty", "reorder_5pct",
                 "rtt_200ms", "geo_satellite", "competing_flow", "bufferbloat"],
    "http/1.1-no-keepalive": ["markov", "loss_1pct", "geo_satellite"],
    "http/3": ["markov", "loss_1pct", "reorder_5pct", "geo_satellite"],
}


# Sessions measured after the transport model was calibrated (simulator 0.3.0),
# kept out of the files it was fitted to: a second seed of the sample, and
# networks never run on real TCP before (GEO + 1% loss, LTE <-> Wi-Fi handover).
NEW_NETWORKS = ["geo_loss_1pct", "lte_to_wifi", "wifi_to_lte"]
CDN_SAMPLE = {"networks": ["markov", "loss_1pct"], "cdns": ["low_hit_rate", "slow_origin", "overloaded_edge"]}

# The three rules added after the first real-TCP checks: PIA, dash.js L2A and
# LoL+. In VOD on the http/1.1 sample (the other algorithms' sessions on those
# cases are in packet_bbr*.jsonl, Cubic side); in low-latency live, with three
# reference rules, on networks where low latency is hard.
CONTROL_VOD_ALGOS = ["pia", "dashjs-l2a", "dashjs-lolp"]
LL_ALGOS = ["throughput", "robust_mpc", "dashjs-dynamic", "pia", "dashjs-l2a", "dashjs-lolp"]
LL_NETWORKS = ["markov", "step_drop", "outage_short", "loss_1pct", "rtt_200ms", "competing_flow", "geo_satellite",
               "geo_loss_1pct"]


# The evidence round: what was simulator only (RESULTS.md, "Evidence"). Plain
# live; the published learned models; seeks and swipes (the player cancels the
# request in flight, as the simulator does); the hls.js, Shaka and ExoPlayer
# models; low-latency live on a clean testbed (Nagle off in the server, the RTT
# split between both directions, chunks timed from their first bytes, as
# dash.js does), plus a few sessions with slow start after idle off.
EVIDENCE_LIVE_ALGOS = ["throughput", "bba0", "bola", "robust_mpc", "dashjs-dynamic", "pia"]
EVIDENCE_LIVE_NETWORKS = ["markov", "step_drop", "outage_short", "loss_1pct", "rtt_200ms", "geo_satellite"]
EVIDENCE_BEHAVIOUR_ALGOS = ["throughput", "bba0", "bola", "robust_mpc", "dashjs-dynamic"]
EVIDENCE_BEHAVIOURS = ["occasional_seek", "short_video_swipe"]
EVIDENCE_BEHAVIOUR_NETWORKS = ["markov", "step_drop", "loss_1pct"]
EVIDENCE_PLAYERS = ["hlsjs", "shaka", "exoplayer"]
EVIDENCE_SSR_NETWORKS = ["markov", "step_drop", "outage_short"]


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
    if suite == "bbr":
        # The same sample under the server's Cubic and BBR, paired session by session.
        return [{"network": n, "protocol": p, "algorithm": a, "seed": s}
                for s in seeds for p in ("http/1.1", "http/1.1-bbr") for n in SAMPLE["http/1.1"] for a in BBR_ALGOS]
    if suite == "extra":
        out = []
        for s in (0, 1):
            for p, nets in SAMPLE.items():
                more = NEW_NETWORKS if p == "http/1.1" else []
                for n in (more if s == 0 else nets + more):
                    out += [{"network": n, "protocol": p, "algorithm": a, "seed": s} for a in ALGOS]
        return out
    if suite == "cdn":
        return [{"network": n, "protocol": "http/1.1", "algorithm": a, "seed": s, "cdn": c}
                for s in (0, 1) for c in CDN_SAMPLE["cdns"] for n in CDN_SAMPLE["networks"] for a in ALGOS]
    if suite == "bbr-extra":
        return [{"network": n, "protocol": p, "algorithm": a, "seed": s}
                for s in (0, 1) for p in ("http/1.1", "http/1.1-bbr")
                for n in (["geo_loss_1pct"] if s == 0 else SAMPLE["http/1.1"] + ["geo_loss_1pct"]) for a in BBR_ALGOS]
    if suite == "control":
        vod = [{"network": n, "protocol": "http/1.1", "algorithm": a, "seed": s}
               for s in (0, 1) for n in SAMPLE["http/1.1"] for a in CONTROL_VOD_ALGOS]
        ll = [{"network": n, "protocol": "http/1.1", "algorithm": a, "seed": s, "mode": "ll_live"}
              for s in (0, 1) for n in LL_NETWORKS for a in LL_ALGOS]
        return ll + vod
    if suite == "evidence":
        base = {"protocol": "http/1.1"}
        out = [{**base, "network": n, "algorithm": a, "seed": s, "mode": "live"}
               for s in (0, 1) for n in EVIDENCE_LIVE_NETWORKS for a in EVIDENCE_LIVE_ALGOS]
        out += [{**base, "network": n, "algorithm": a, "seed": s, "published": True}
                for s in (0, 1) for n in SAMPLE["http/1.1"] for a in ("fugu_lite", "pensieve")]
        out += [{**base, "network": n, "algorithm": a, "seed": s, "behaviour": b}
                for s in (0, 1) for b in EVIDENCE_BEHAVIOURS for n in EVIDENCE_BEHAVIOUR_NETWORKS
                for a in EVIDENCE_BEHAVIOUR_ALGOS]
        out += [{**base, "network": n, "algorithm": a, "seed": s}
                for s in (0, 1) for n in SAMPLE["http/1.1"] for a in EVIDENCE_PLAYERS]
        out += [{**base, "network": n, "algorithm": a, "seed": s, "mode": "ll_live", "clean": True}
                for s in (0, 1) for n in LL_NETWORKS for a in LL_ALGOS]
        out += [{**base, "network": n, "algorithm": a, "seed": 0, "mode": "ll_live", "clean": True, "ssr": False}
                for n in EVIDENCE_SSR_NETWORKS for a in LL_ALGOS]
        return out
    if suite == "fugu-eval":
        return [{"network": n, "protocol": "http/1.1", "algorithm": a, "seed": s, "fugu_model": fugu_model}
                for s in seeds for n in SAMPLE["http/1.1"] for a in FUGU_EVAL_ALGOS]
    return [{"network": n, "protocol": p, "algorithm": a, "seed": s}
            for s in seeds for p, nets in SAMPLE.items() for n in nets for a in ALGOS]


DEFAULT_OUT = {"matrix": "results/packet_raw.jsonl", "fugu-collect": "results/fugu_insitu_collect.jsonl",
               "fugu-collect-self": "results/fugu_insitu_collect.jsonl",
               "fugu-eval": "results/fugu_insitu_eval.jsonl", "bbr": "results/packet_bbr.jsonl",
               "extra": "results/packet_extra.jsonl", "cdn": "results/packet_cdn.jsonl",
               "bbr-extra": "results/packet_bbr_extra.jsonl", "control": "results/packet_control.jsonl",
               "evidence": "results/packet_evidence.jsonl"}


def run_docker(out: Path, job_list: list[dict], parallel: int) -> None:
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(ROOT / "abrbench/packet")], check=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "results") as tmp:
        (Path(tmp) / "jobs.json").write_text(json.dumps(job_list))
        subprocess.run(["docker", "run", "--rm", "--privileged",
                        "-v", f"{ROOT}:/bench:ro", "-v", f"{out}:/out/raw.jsonl",
                        "-v", f"{tmp}:/jobs:ro", IMAGE,
                        "python", "-m", "abrbench.packet.emulate", "--jobs", "/jobs/jobs.json",
                        "--parallel", str(parallel), "--out", "/out/raw.jsonl"], check=True)


def run_lima(out: Path, job_list: list[dict], parallel: int) -> None:
    """Run in the Lima VM: copy jobs and earlier results in (so it resumes), run, copy results out."""
    def shell(*cmd: str) -> None:
        subprocess.run(["limactl", "shell", LIMA_VM, "--", *cmd], check=True)
    shell("sudo", "mkdir", "-p", "-m", "777", LIMA_DIR)
    with tempfile.TemporaryDirectory() as tmp:
        jobs_file = Path(tmp) / "jobs.json"
        jobs_file.write_text(json.dumps(job_list))
        subprocess.run(["limactl", "copy", str(jobs_file), f"{LIMA_VM}:{LIMA_DIR}/jobs.json"], check=True)
    subprocess.run(["limactl", "copy", str(out), f"{LIMA_VM}:{LIMA_DIR}/out.jsonl"], check=True)
    try:
        shell("sudo", "env", "PYTHONDONTWRITEBYTECODE=1", "bash", "-c",
              f"cd {ROOT} && /opt/venv/bin/python -m abrbench.packet.emulate --jobs {LIMA_DIR}/jobs.json "
              f"--parallel {parallel} --out {LIMA_DIR}/out.jsonl")
    finally:
        subprocess.run(["limactl", "copy", f"{LIMA_VM}:{LIMA_DIR}/out.jsonl", str(out)], check=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parallel", type=int, default=8)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0])
    ap.add_argument("--only-compare", action="store_true")
    ap.add_argument("--suite", choices=sorted(DEFAULT_OUT), default="matrix")
    ap.add_argument("--out", default=None)
    ap.add_argument("--fugu-model", default=FUGU_MODEL, help="model Fugu plays with (repository-relative)")
    ap.add_argument("--runner", choices=["docker", "lima"], default="docker")
    args = ap.parse_args()
    if args.suite == "fugu-eval" and args.seeds == [0]:
        args.seeds = [0, 1]
    out = ROOT / (args.out or DEFAULT_OUT[args.suite])
    if not args.only_compare:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.touch()
        runner = run_lima if args.runner == "lima" else run_docker
        runner(out, jobs(args.seeds, args.suite, args.fugu_model), args.parallel)
    if args.suite == "matrix":
        from abrbench.packet.compare import build_report
        print(build_report(out))
    elif args.suite == "bbr":
        from abrbench.packet.bbr import report as bbr_report
        print(bbr_report())
    elif args.suite == "fugu-eval":
        from abrbench.sota.fugu_insitu import report
        print(report(out))
    elif args.suite in ("extra", "cdn", "bbr-extra", "control"):
        print(f"collected sessions in {out}; report: .venv/bin/python -m abrbench.packet.heldout")
    else:
        print(f"collected sessions in {out}; next: .venv/bin/python -m abrbench.sota.fugu_insitu --train")


if __name__ == "__main__":
    main()
