"""Reproduce Sabre's published comparison of BOLA, throughput and DYNAMIC, and
run the bench's algorithms in the same simulator.

Sabre (Spiteri, Sitaraman, Sparacio, MMSys 2018; github.com/UMass-LIDS/sabre,
BSD-2-Clause) is the simulator the BOLA and DYNAMIC authors used to design
the rules now in dash.js. Setup of the paper's Figure 11 "4G VOD": 40 Belgian
4G logs (example/mmsys18/4Glogs), Big Buck Bunny 4K ladder (bbb4k.json,
3 s segments), 25 s buffer, BOLA-O oscillation fix (-ao).

Each Sabre run is a separate ``python3 -I sabre.py`` process (Sabre keeps its
state in globals); ours run through abrbench/sota/sabre_ours.py.

    python -m abrbench.sota.sabre_bench [--repo data/sota/sabre]
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import statistics as st
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPO = ROOT / "data" / "sota" / "sabre"
ADAPTER = Path(__file__).resolve().parent / "sabre_ours.py"


def _ours():
    from abrbench.algorithms import BBA, BOLA, DashDynamic, RobustMPC, ThroughputRule
    from abrbench.learned.fugu import FuguLite
    from abrbench.learned.pensieve import Pensieve
    # Pinned to the models the published Sabre rows were measured with
    # (trained on simulator 0.1.0; see abrbench.sota.pensieve_bench.ours).
    K = Path(__file__).resolve().parents[2] / "models" / "sim010"
    return {"bola": BOLA, "bola (Sabre parameters)": lambda: BOLA(sabre_params=(25.0, 5.0), bola_o=True),
            "dashjs-dynamic": DashDynamic, "throughput": ThroughputRule, "bba-pensieve": BBA,
            "robust_mpc": RobustMPC, "fugu_lite": lambda: FuguLite(K / "fugu_lite.npz", min_fraction=None),
            "pensieve": lambda: Pensieve(K / "pensieve.npz")}


class _Lazy(dict):
    def __missing__(self, k):
        self.update(_ours())
        return dict.__getitem__(self, k)


OURS = _Lazy()

# Sabre's own algorithms as the paper ran them (generate.py, figure 11), plus
# the same without abandonment, which the bench's algorithms do not do.
REFERENCE = {
    "BOLA (Sabre)": ["-ao", "-a", "bola"],
    "BOLA-E (Sabre)": ["-ao", "-a", "bolae"],
    "THROUGHPUT (Sabre)": ["-ao", "-a", "throughput"],
    "DYNAMIC (Sabre)": ["-ao", "-a", "dynamic"],
    "BOLA (Sabre), no abandonment": ["-ao", "-a", "bola", "-noa"],
    "DYNAMIC (Sabre), no abandonment": ["-ao", "-a", "dynamic", "-noa"],
    "THROUGHPUT (Sabre), no abandonment": ["-ao", "-a", "throughput", "-noa"],
}
COUNTERPART = {"bola": "BOLA (Sabre), no abandonment",
               "bola (Sabre parameters)": "BOLA (Sabre), no abandonment", "dashjs-dynamic": "DYNAMIC (Sabre), no abandonment",
               "throughput": "THROUGHPUT (Sabre), no abandonment"}

METRICS = {"time average played bitrate": "bitrate_kbps", "rebuffer ratio": "rebuffer_ratio",
           "time average bitrate change": "change_kbps", "time average played utility": "utility",
           "time average score": "score", "total rebuffer": "rebuffer_s"}


def run_sabre(repo: Path, trace: Path, args: list[str], algo: str | None = None) -> dict:
    cmd = [sys.executable, "-I", str(repo / "src" / "sabre.py"), "-n", str(trace),
           "-m", str(repo / "example" / "mmsys18" / "bbb4k.json"), "-b", "25"] + args
    env = dict(os.environ)
    if algo:
        env["ABRBENCH_ALGO"] = algo
    out = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=600)
    if out.returncode:
        raise RuntimeError(out.stderr[-2000:])
    res = {}
    for line in out.stdout.splitlines():
        k, _, v = line.partition(":")
        if k.strip() in METRICS:
            res[METRICS[k.strip()]] = float(v)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "sota_sabre")
    a = ap.parse_args()
    traces = sorted((a.repo / "example" / "mmsys18" / "4Glogs").glob("*.json"))
    if not traces:
        raise SystemExit(f"Sabre not found in {a.repo}; see README (Reproducing published results).")
    jobs = [(name, t, args, None) for name, args in REFERENCE.items() for t in traces]
    # The 4K ladder (1-35 Mbps) is far above the 0.3-4.3 Mbps the learned
    # policies were trained on: they run out of distribution here.
    jobs += [(name, t, ["-ao", "-a", str(ADAPTER)], name) for name in ("bola", "bola (Sabre parameters)",
                                                                      "dashjs-dynamic", "throughput",
                                                                      "bba-pensieve", "robust_mpc", "fugu_lite",
                                                                      "pensieve") for t in traces]
    with ThreadPoolExecutor(os.cpu_count() or 4) as ex:
        results = list(ex.map(lambda j: (j[0], j[1].name, run_sabre(a.repo, j[1], j[2], j[3])), jobs))
    with open(a.out.with_suffix(".csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["scheme", "trace"] + list(METRICS.values()))
        for name, tname, r in results:
            w.writerow([name, tname] + [r.get(k, "") for k in METRICS.values()])
    by = {}
    for name, tname, r in results:
        by.setdefault(name, {})[tname] = r
    L = ["# Sabre benchmark: the BOLA / DYNAMIC authors' simulator", "",
         "Setup of Figure 11 \"4G VOD\" in Spiteri et al., MMSys 2018: 40 Belgian 4G logs, Big Buck Bunny 4K "
         "ladder (bbb4k.json, 3 s segments), 25 s buffer, -ao. Sabre commit 09b03bb. "
         "Sabre's metrics: time-average played bitrate, rebuffer ratio (stall time / play time), time-average "
         "bitrate change, and its score = log-utility - 5 x rebuffer per segment. +/- = 95% CI over traces.", "",
         "| Scheme | Bitrate (kbps) | Rebuffer ratio | Bitrate change (kbps per segment) | Sabre score |",
         "|---|---|---|---|---|"]
    for name, per in by.items():
        def c(k):
            xs = [per[t][k] for t in per]
            return st.mean(xs), 1.96 * st.stdev(xs) / math.sqrt(len(xs))
        b, rr, ch, sc = c("bitrate_kbps"), c("rebuffer_ratio"), c("change_kbps"), c("score")
        label = name if "Sabre" in name else f"{name} (ours, in Sabre)"
        L.append(f"| {label} | {b[0]:.0f} +/- {b[1]:.0f} | {rr[0]:.4f} +/- {rr[1]:.4f} | {ch[0]:.0f} | "
                 f"{sc[0]:.3f} +/- {sc[1]:.3f} |")
    L += ["", "## Same design, Sabre's vs ours (per trace)", "",
          "| Ours | Sabre's | Bitrate ours / Sabre | Rebuffer ratio ours / Sabre | Traces within 2% bitrate |",
          "|---|---|---|---|---|"]
    for mine, ref in COUNTERPART.items():
        ts = sorted(by[ref])
        a1 = [by[mine][t]["bitrate_kbps"] for t in ts]
        b1 = [by[ref][t]["bitrate_kbps"] for t in ts]
        close = sum(abs(x - y) <= 0.02 * y for x, y in zip(a1, b1))
        L.append(f"| {mine} | {ref} | {st.mean(a1):.0f} / {st.mean(b1):.0f} | "
                 f"{st.mean(by[mine][t]['rebuffer_ratio'] for t in ts):.4f} / "
                 f"{st.mean(by[ref][t]['rebuffer_ratio'] for t in ts):.4f} | {close}/{len(ts)} |")
    a.out.with_suffix(".md").write_text("\n".join(L) + "\n")
    print(a.out.with_suffix(".md").read_text())


if __name__ == "__main__":
    main()
