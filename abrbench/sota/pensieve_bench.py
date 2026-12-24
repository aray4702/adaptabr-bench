"""Reproduce the Pensieve benchmark and compare with published per-trace logs.

The benchmark is the one Pensieve (Mao et al., SIGCOMM 2017) introduced and
Pensieve-PPO (github.com/godka/Pensieve-PPO, torch branch, BSD-2-Clause)
packages with per-trace logs of 11 schemes: 142 Norway 3G (HSDPA) test
traces, the "Envivio" video (48 x 4 s chunks, 300-4300 kbps), 80 ms RTT,
95% packet payload, 60 s buffer cap and linear QoE (bitrate Mbps - 4.3 x stall
- |switch|). The score is the mean per-chunk QoE excluding the first chunk,
averaged over traces, as Pensieve-PPO's plot.py computes it.

``PensieveEnv`` is a line-by-line port of Pensieve-PPO's ``fixed_env.py``, so
our algorithms see exactly the downloads the published schemes saw. Every
session starts with quality 1 (750 kbps), as in the original test scripts.

The files are not redistributed: fetch the repo into data/sota/pensieve-ppo
(see README). Usage::

    python -m abrbench.sota.pensieve_bench [--repo data/sota/pensieve-ppo]
"""

from __future__ import annotations

import argparse
import math
import os
import statistics as st
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from abrbench.types import Decision, Observation, PlaybackMode, RequestRecord

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPO = ROOT / "data" / "sota" / "pensieve-ppo"
MODELS = ROOT / "models" / "sota"

BITRATES_KBPS = (300, 750, 1200, 1850, 2850, 4300)
CHUNK_S = 4.0
TOTAL_CHUNKS = 48
BUFFER_CAP_MS = 60_000.0
DRAIN_SLEEP_MS = 500.0
PAYLOAD = 0.95
RTT_MS = 80.0
DEFAULT_QUALITY = 1
REBUF_PENALTY = 4.3

# Published schemes in the logs, with the paper each comes from.
PUBLISHED = {
    "bb": "BBA as in Pensieve's test scripts (buffer-based)",
    "rb": "rate-based (harmonic mean of the last 5 throughputs)",
    "mpc": "RobustMPC (Yin et al., SIGCOMM 2015), Pensieve's implementation",
    "bola": "BOLA (Spiteri et al., INFOCOM 2016), Pensieve-PPO's revised version",
    "quetra": "QUETRA (Yadav et al., MMSys 2017), queueing-theory buffer rule",
    "hyb": "HYB, throughput x buffer hybrid (as in Comyco / Pensieve-PPO)",
    "rl": "Pensieve (Mao et al., SIGCOMM 2017), original A3C model",
    "cmc": "Comyco (Huang et al., ACM MM 2019), imitation learning",
    "genet_test": "Genet (Xia et al., SIGCOMM 2022), curriculum-trained RL",
    "netllm": "NetLLM (Wu et al., SIGCOMM 2024), Llama2-7B adapted to ABR",
    "ppo": "Pensieve-PPO pretrained model (godka), PPO instead of A3C",
}


def load_traces(folder: Path) -> list[tuple[str, list[float], list[float]]]:
    out = []
    for name in sorted(os.listdir(folder)):
        t, bw = [], []
        with open(folder / name, "rb") as f:
            for line in f:
                p = line.split()
                if len(p) >= 2:
                    t.append(float(p[0]))
                    bw.append(float(p[1]))
        out.append((name, t, bw))
    return out


def load_sizes(repo: Path) -> list[list[int]]:
    """sizes[q][chunk] in bytes."""
    out = []
    for q in range(len(BITRATES_KBPS)):
        text = (repo / "src" / "envivio" / f"video_size_{q}").read_text()
        out.append([int(line.split()[0]) for line in text.splitlines() if line.strip()])
    return out


class PensieveEnv:
    """Port of Pensieve-PPO src/fixed_env.py (one trace, one video)."""

    def __init__(self, cooked_time: list[float], cooked_bw: list[float], sizes: list[list[int]],
                 start_ptr: int = 1) -> None:
        # start_ptr > 1 starts the video part-way into the trace, as Pensieve's
        # training environment (env.py) does at random; the test env uses 1.
        self.t, self.bw, self.sizes = cooked_time, cooked_bw, sizes
        self.ptr = start_ptr
        self.last_time = self.t[start_ptr - 1]
        self.buffer_ms = 0.0
        self.chunk = 0

    def get_chunk(self, q: int):
        size = self.sizes[q][self.chunk]
        delay, sent = 0.0, 0.0
        while True:
            throughput = self.bw[self.ptr] * 1e6 / 8
            duration = self.t[self.ptr] - self.last_time
            payload = throughput * duration * PAYLOAD
            if sent + payload > size:
                frac = (size - sent) / throughput / PAYLOAD
                delay += frac
                self.last_time += frac
                break
            sent += payload
            delay += duration
            self.last_time = self.t[self.ptr]
            self.ptr += 1
            if self.ptr >= len(self.bw):
                self.ptr, self.last_time = 1, 0.0
        delay = delay * 1000 + RTT_MS
        rebuf = max(delay - self.buffer_ms, 0.0)
        self.buffer_ms = max(self.buffer_ms - delay, 0.0) + CHUNK_S * 1000
        sleep = 0.0
        if self.buffer_ms > BUFFER_CAP_MS:
            sleep = math.ceil((self.buffer_ms - BUFFER_CAP_MS) / DRAIN_SLEEP_MS) * DRAIN_SLEEP_MS
            self.buffer_ms -= sleep
            left = sleep
            while True:
                duration = self.t[self.ptr] - self.last_time
                if duration > left / 1000:
                    self.last_time += left / 1000
                    break
                left -= duration * 1000
                self.last_time = self.t[self.ptr]
                self.ptr += 1
                if self.ptr >= len(self.bw):
                    self.ptr, self.last_time = 1, 0.0
        self.chunk += 1
        return delay, sleep, self.buffer_ms / 1000, rebuf / 1000, size


def run_trace(algo, cooked_time, cooked_bw, sizes, start_ptr: int = 1) -> list[tuple]:
    """Rows like the published logs: (time_s, kbps, buffer_s, rebuf_s, size, delay_ms, reward)."""
    env = PensieveEnv(cooked_time, cooked_bw, sizes, start_ptr)
    if hasattr(algo, "reset"):
        algo.reset()
    bitrates = tuple(b * 1000 for b in BITRATES_KBPS)
    q, last_q, now_ms = DEFAULT_QUALITY, DEFAULT_QUALITY, 0.0
    history: list[RequestRecord] = []
    rows = []
    for i in range(TOTAL_CHUNKS):
        start_ms = now_ms
        delay, sleep, buffer_s, rebuf, size = env.get_chunk(q)
        now_ms += delay + sleep
        reward = BITRATES_KBPS[q] / 1000 - REBUF_PENALTY * rebuf - abs(BITRATES_KBPS[q] - BITRATES_KBPS[last_q]) / 1000
        rows.append((now_ms / 1000, BITRATES_KBPS[q], buffer_s, rebuf, size, delay, reward))
        history.append(RequestRecord(segment_index=i, quality=q, size_bytes=size, request_time_s=start_ms / 1000,
                                     ttfb_s=RTT_MS / 1000, transfer_time_s=max(delay - RTT_MS, 1e-3) / 1000))
        last_q = q
        if i + 1 == TOTAL_CHUNKS:
            break
        obs = Observation(now_s=now_ms / 1000, mode=PlaybackMode.VOD, buffer_s=buffer_s, last_quality=q,
                          segment_index=i + 1, segments_remaining=TOTAL_CHUNKS - i - 1, segment_duration_s=CHUNK_S,
                          bitrates_bps=bitrates,
                          upcoming_sizes=tuple(tuple(sizes[k][c] for k in range(len(bitrates)))
                                               for c in range(i + 1, TOTAL_CHUNKS)),
                          history=tuple(history))
        d = algo.decide(obs)
        q = int(d.quality if isinstance(d, Decision) else d)
    return rows


def score(rows) -> dict[str, float]:
    r = [x[6] for x in rows]
    return {"qoe": st.mean(r[1:]), "bitrate_kbps": st.mean(x[1] for x in rows),
            "stall_s": sum(x[3] for x in rows[1:]),
            "switch_mbps": st.mean(abs(a[1] - b[1]) / 1000 for a, b in zip(rows[1:], rows[:-1]))}


def read_log(path: Path) -> list[tuple]:
    rows = []
    with open(path) as f:
        for line in f:
            p = line.split()
            if len(p) > 1:
                rows.append((float(p[0]), float(p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[5]),
                             float(p[-1])))
    return rows


class PensievePPO:
    """Pensieve-PPO's pretrained actor (torch branch, nn_model_ep_155400.pth),
    run in NumPy with the exact state of its test.py. ``sample=True`` draws
    the action with Gumbel noise as test.py does; otherwise the most likely
    quality is taken."""

    name, version = "pensieve_ppo", "1"

    def __init__(self, path: Path = MODELS / "pensieve_ppo_actor.npz", sample: bool = False, seed: int = 42) -> None:
        self.w = dict(np.load(path))
        self.sample = sample
        self.rng = np.random.default_rng(seed)
        self.reset()

    def reset(self) -> None:
        self.s = np.zeros((6, 8))

    def _lin(self, name, x):
        return x @ self.w[name + ".weight"].T + self.w[name + ".bias"]

    def probs(self, s: np.ndarray) -> np.ndarray:
        relu = lambda v: np.maximum(v, 0)
        parts = [relu(self._lin("fc1_actor", s[0:1, -1])), relu(self._lin("fc2_actor", s[1:2, -1])),
                 relu(self._lin("conv1_actor", s[2, :])), relu(self._lin("conv2_actor", s[3, :])),
                 relu(self._lin("conv3_actor", s[4, :6])), relu(self._lin("fc3_actor", s[5:6, -1]))]
        h = relu(self._lin("fc4_actor", np.concatenate(parts)))
        z = self._lin("pi_head", h)
        p = np.exp(z - z.max())
        return np.clip(p / p.sum(), 1e-4, 1 - 1e-4)

    def decide(self, obs: Observation) -> Decision:
        r = obs.history[-1]
        delay_ms = r.total_time_s * 1000
        s = np.roll(self.s, -1, axis=1)
        s[0, -1] = obs.bitrates_bps[r.quality] / max(obs.bitrates_bps)
        s[1, -1] = obs.buffer_s / 10
        s[2, -1] = r.size_bytes / delay_ms / 1000
        s[3, -1] = delay_ms / 1000 / 10
        s[4, :6] = np.array(obs.upcoming_sizes[0]) / 1e6
        s[5, -1] = min(obs.segments_remaining, 48) / 48
        self.s = s
        p = self.probs(s)
        if self.sample:
            return Decision(int(np.argmax(np.log(p) + self.rng.gumbel(size=len(p)))))
        return Decision(int(np.argmax(p)))


class PensieveMPCScript:
    """RobustMPC as Pensieve's test/mpc.py runs it (hongzimao/pensieve, MIT),
    matched to Pensieve-PPO's published `mpc` log. Same estimator as
    robust_mpc (harmonic mean of the last 5 downloads, divided by 1 + the
    largest of the last 5 relative errors) and the same 5-chunk QoE plan, with
    the script's three details:

    * ``last_tie``: among equally good plans the *last* one enumerated wins
      (``reward >= max_reward``); robust_mpc keeps the first.
    * ``phantom``: near the end of the video the plan covers
      min(5, chunks left + 1) chunks, the extra one being the 49th entry of the
      size table. (The script as published also plans one chunk ahead of the
      one it requests, ``index = last_index + position + 1``; the published log
      matches the version without that offset.)
    * ``carry``: the error memory is a module-level list, so it carries over
      from one test video to the next, in the order the traces were listed.
    """

    name, version = "robust_mpc_pensieve_script", "1"

    def __init__(self, sizes: list[list[int]], carry: bool = True, phantom: bool = True,
                 last_tie: bool = True) -> None:
        import itertools
        self.sz = np.array(sizes, dtype=float)
        self.carry, self.phantom, self.last_tie = carry, phantom, last_tie
        self.combos = np.array(list(itertools.product(range(6), repeat=5)))
        self.br = np.array(BITRATES_KBPS, dtype=float)
        self.past_errors: list[float] = []
        self.past_ests: list[float] = []
        self.reset()

    def reset(self) -> None:
        self.state = np.zeros(8)
        if not self.carry:
            self.past_errors, self.past_ests = [], []

    def forecast(self, obs: Observation) -> float:
        r = obs.history[-1]
        self.state = np.roll(self.state, -1)
        self.state[-1] = float(r.size_bytes) / float(r.total_time_s * 1000) / 1000.0  # MB/s, as the script
        cur = self.state[-1]
        self.past_errors.append(abs(self.past_ests[-1] - cur) / float(cur) if self.past_ests else 0.0)
        pb = self.state[-5:]
        while pb[0] == 0.0:
            pb = pb[1:]
        harm = 1.0 / (sum(1 / float(v) for v in pb) / len(pb))
        self.past_ests.append(harm)
        return harm / (1 + float(max(self.past_errors[-5:])))

    def plan(self, fbw: float, buffer_s: float, last_q: int, next_index: int) -> int:
        left = TOTAL_CHUNKS - next_index
        n = 5 if left >= 5 else (min(5, left + 1) if self.phantom else left)
        c = self.combos[:, :n]
        buf = np.full(len(c), float(buffer_s))
        reb = np.zeros(len(c))
        bsum = np.zeros(len(c))
        smooth = np.zeros(len(c))
        lq = np.full(len(c), last_q)
        for k in range(n):
            idx = next_index + k
            size = self.sz[c[:, k], idx] if 0 <= idx <= 48 else np.zeros(len(c))
            dt = (size / 1000000.0) / fbw
            short = buf < dt
            reb = reb + np.where(short, dt - buf, 0.0)
            buf = np.where(short, 0.0, buf - dt) + 4
            bsum += self.br[c[:, k]]
            smooth += np.abs(self.br[c[:, k]] - self.br[lq])
            lq = c[:, k]
        reward = bsum / 1000.0 - REBUF_PENALTY * reb - smooth / 1000.0
        best = len(c) - 1 - int(np.argmax(reward[::-1])) if self.last_tie else int(np.argmax(reward))
        return int(c[best, 0])

    def decide(self, obs: Observation) -> Decision:
        fbw = self.forecast(obs)
        return Decision(self.plan(fbw, obs.buffer_s, obs.last_quality, TOTAL_CHUNKS - obs.segments_remaining))


class _Forced:
    """Plays a published log's decisions and records what `inner` would choose
    at each step from the same state (teacher forcing)."""

    name, version = "forced", "1"

    def __init__(self, inner) -> None:
        self.inner, self.log, self.i, self.choices = inner, [], 0, []

    def reset(self) -> None:
        self.inner.reset()
        self.i = 0

    def decide(self, obs: Observation) -> Decision:
        self.choices.append((self.i + 1, int(self.inner.decide(obs).quality)))
        self.i += 1
        return Decision(BITRATES_KBPS.index(int(self.log[self.i][1])))


def forced_agreement(make, scheme: str, repo: Path = DEFAULT_REPO) -> tuple[float, dict[int, int]]:
    """Share of decisions where `make()` picks the published scheme's quality
    when it sees the published session's own history; and the misses per chunk."""
    traces, sizes = load_traces(repo / "src" / "test"), load_sizes(repo)
    inner = make(sizes)
    agree = total = 0
    misses: dict[int, int] = {}
    for name, t, bw in traces:
        f = _Forced(inner)
        f.log = read_log(repo / "src" / "baselines" / f"log_sim_{scheme}_{name}")
        run_trace(f, t, bw, sizes)
        for i, q in f.choices:
            if i < len(f.log):
                total += 1
                ok = BITRATES_KBPS[q] == int(f.log[i][1])
                agree += ok
                if not ok:
                    misses[i] = misses.get(i, 0) + 1
    return agree / total, misses


def _mpc_carry_check(repo: Path = DEFAULT_REPO, first: int = 5) -> tuple[float, float]:
    """The script's error memory depends on which video played before; the
    order is not in the published logs. For each test trace, the share of its
    first `first` decisions matched (a) with no memory carried in and (b) with
    the memory left by the best-fitting other test trace."""
    traces, sizes = load_traces(repo / "src" / "test"), load_sizes(repo)
    planner = PensieveMPCScript(sizes)
    info = {}
    for name, t, bw in traces:
        log = read_log(repo / "src" / "baselines" / f"log_sim_mpc_{name}")
        rec = []

        class Rec:
            def reset(self):
                self.i = 0

            def decide(self, obs):
                r = obs.history[-1]
                rec.append((float(r.size_bytes) / float(r.total_time_s * 1000) / 1000.0, obs.buffer_s,
                            obs.last_quality, TOTAL_CHUNKS - obs.segments_remaining))
                self.i += 1
                return Decision(BITRATES_KBPS.index(int(log[self.i][1])))
        run_trace(Rec(), t, bw, sizes)
        state, ests, errs = np.zeros(8), [], []
        for cur, *_ in rec:
            state = np.roll(state, -1)
            state[-1] = cur
            pb = state[-5:]
            while pb[0] == 0.0:
                pb = pb[1:]
            errs.append(abs(ests[-1] - cur) / cur if ests else 0.0)
            ests.append(1.0 / (sum(1 / float(v) for v in pb) / len(pb)))
        info[name] = (rec, [BITRATES_KBPS.index(int(x[1])) for x in log], ests, errs)
    none_ok = best_ok = total = 0
    for b, (rec, pub, ests, errs) in info.items():
        cands = [(None, [])] + [(info[a][2][-1], info[a][3][-4:]) for a in info if a != b]
        hits = np.zeros(len(cands), dtype=int)
        for k in range(first):
            for j, (est_a, tail) in enumerate(cands):
                e0 = abs(est_a - rec[0][0]) / rec[0][0] if est_a is not None else 0.0
                window = (tail + [e0] + errs[1:k + 1])[-5:]
                q = planner.plan(ests[k] / (1 + max(window)), rec[k][1], rec[k][2], rec[k][3])
                hits[j] += q == pub[k + 1]
        total += first
        none_ok += hits[0]
        best_ok += hits.max()
    return none_ok / total, best_ok / total


def mpc_study(out_md: Path, repo: Path = DEFAULT_REPO) -> None:
    """How far robust_mpc is from the published RobustMPC log, and why."""
    from abrbench.algorithms import RobustMPC
    rows = [("robust_mpc (ours)", lambda s: RobustMPC()),
            ("script port, first-best tie, no phantom chunk, memory reset per video",
             lambda s: PensieveMPCScript(s, carry=False, phantom=False, last_tie=False)),
            ("+ last-best tie", lambda s: PensieveMPCScript(s, carry=False, phantom=False)),
            ("+ phantom 49th chunk near the end", lambda s: PensieveMPCScript(s, carry=False)),
            ("+ error memory carried across videos (the script)", lambda s: PensieveMPCScript(s))]
    L = ["# RobustMPC: our implementation vs Pensieve's published log", "",
         "Teacher forcing: every decision is made from the published session's own history (the published "
         "choices are played), so one different choice does not change the states that follow. 142 test traces, "
         "47 decisions each.", "", "| Implementation | Same quality as the log | Most misses at chunk |", "|---|---|---|"]
    for label, make in rows:
        share, misses = forced_agreement(make, "mpc", repo)
        top = ", ".join(f"{i} ({n})" for i, n in sorted(misses.items(), key=lambda x: -x[1])[:4])
        L.append(f"| {label} | {share:.1%} | {top} |")
    none, best = _mpc_carry_check(repo)
    L += ["", f"Carried-over memory: the published run's trace order is unknown. Over the first 5 decisions of every "
          f"trace, the script matches {none:.1%} with no memory carried in, and {best:.1%} with the memory left by "
          "the best-fitting other test trace (an upper bound: one predecessor is picked per trace)."]
    out_md.write_text("\n".join(L) + "\n")
    print("\n".join(L))


def ours() -> dict:
    from abrbench.algorithms import (BBA, BBA0, BOLA, DashDynamic, ExoPlayer, HlsJs, RobustMPC, Shaka,
                                     ThroughputRule)
    from abrbench.learned.fugu import FuguLite
    from abrbench.learned.pensieve import Pensieve
    V = ROOT / "models" / "variants"
    # The published rows were measured with the models trained on simulator
    # 0.1.0 (kept in models/sim010/); rerunning with the retrained models
    # needs the reference repos, so these rows stay pinned to what was run.
    K = ROOT / "models" / "sim010"
    return {
        "throughput": ThroughputRule, "bba-pensieve": BBA, "bba0": BBA0, "bola": BOLA, "robust_mpc": RobustMPC,
        "dashjs-dynamic": DashDynamic, "hlsjs": HlsJs, "shaka": Shaka, "exoplayer": ExoPlayer,
        "fugu_lite": lambda: FuguLite(K / "fugu_lite.npz", min_fraction=None),
        "fugu_lite_hedged": lambda: FuguLite(K / "fugu_lite.npz", hedge=True, min_fraction=None),
        "pensieve": lambda: Pensieve(K / "pensieve.npz"), "pensieve_tuned": lambda: Pensieve(V / "pensieve_tuned.npz"),
        # our Pensieve implementation retrained on this benchmark's training traces
        # (python -m abrbench.learned.train_pensieve --bench pensieve ...)
        "pensieve, trained on benchmark": lambda: Pensieve(MODELS / "pensieve_ours_bench.npz"),
        "pensieve_tuned, trained on benchmark": lambda: Pensieve(MODELS / "pensieve_ours_bench_tuned.npz"),
        "pensieve_ppo (argmax)": PensievePPO,
        "pensieve_ppo (sampled)": lambda: PensievePPO(sample=True),
        # RobustMPC as Pensieve's test/mpc.py runs it (the published `mpc` log)
        "robust_mpc, Pensieve's script (port)": lambda: PensieveMPCScript(load_sizes(DEFAULT_REPO)),
        # Pensieve-PPO's recipe trained here from scratch (abrbench.sota.train_pensieve_ppo),
        # checkpoint chosen on the training traces; three seeds
        **{f"pensieve_ppo recipe, ours seed {k} ({mode})":
           (lambda k=k, mode=mode: PensievePPO(MODELS / f"pensieve_ppo_ours_s{k}.npz", sample=mode == "sampled"))
           for k in range(3) for mode in ("argmax", "sampled")},
    }


# Our algorithm -> the published scheme that implements the same design.
COUNTERPART = {"bba-pensieve": "bb", "throughput": "rb", "robust_mpc": "mpc",
               "robust_mpc, Pensieve's script (port)": "mpc", "bola": "bola",
               "pensieve": "rl", "pensieve_tuned": "rl", "pensieve, trained on benchmark": "rl",
               "pensieve_tuned, trained on benchmark": "rl", "pensieve_ppo (argmax)": "ppo",
               "pensieve_ppo (sampled)": "ppo",
               **{f"pensieve_ppo recipe, ours seed {k} ({m})": "ppo" for k in range(3) for m in ("argmax", "sampled")}}


def _run(args):
    name, repo = args
    traces, sizes = load_traces(repo / "src" / "test"), load_sizes(repo)
    algo = ours()[name]()
    out = {}
    for tname, t, bw in traces:
        if name.endswith("(sampled)"):
            algo.rng = np.random.default_rng(42 + len(out))  # one fixed noise stream per trace
        rows = run_trace(algo, t, bw, sizes)
        out[tname] = (score(rows), [r[1] for r in rows])
    return name, out


def published(repo: Path) -> dict:
    base = repo / "src" / "baselines"
    out = {}
    for scheme in PUBLISHED:
        out[scheme] = {}
        for f in sorted(os.listdir(base)):
            if f.startswith(f"log_sim_{scheme}_norway"):
                rows = read_log(base / f)
                out[scheme][f[len(f"log_sim_{scheme}_"):]] = (score(rows), [r[1] for r in rows])
    return out


def _ci(xs):
    m = st.mean(xs)
    h = 1.96 * st.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else 0.0
    return m, h


def report(ref: dict, mine: dict, out_md: Path, out_csv: Path) -> None:
    import csv
    traces = sorted(next(iter(ref.values())))
    with open(out_csv, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "scheme", "trace", "qoe", "bitrate_kbps", "stall_s", "switch_mbps"])
        for src, d in (("published", ref), ("ours", mine)):
            for scheme, per in d.items():
                for t in traces:
                    m = per[t][0]
                    w.writerow([src, scheme, t, f"{m['qoe']:.6f}", f"{m['bitrate_kbps']:.1f}", f"{m['stall_s']:.4f}",
                                f"{m['switch_mbps']:.4f}"])
    rows = []
    for src, d in (("published", ref), ("ours", mine)):
        for scheme, per in d.items():
            q, h = _ci([per[t][0]["qoe"] for t in traces])
            rows.append((q, src, scheme, h, st.mean(per[t][0]["bitrate_kbps"] for t in traces),
                         st.mean(per[t][0]["stall_s"] for t in traces), st.mean(per[t][0]["switch_mbps"] for t in traces)))
    rows.sort(reverse=True)
    L = ["# Pensieve benchmark: published schemes and ours", "",
         "142 Norway 3G (HSDPA) test traces, Envivio video (48 x 4 s, 300-4300 kbps), Pensieve's simulator "
         "(ported line by line from Pensieve-PPO's fixed_env.py; replaying the published decisions reproduces "
         "every logged download time and reward exactly). QoE = mean per-chunk bitrate (Mbps) - 4.3 x stall (s) "
         "- |switch| (Mbps), first chunk excluded, averaged over traces (Pensieve-PPO's plot.py). Published = "
         "per-trace logs shipped with Pensieve-PPO (torch branch, commit a1b2579). +/- = 95% CI over traces.", "",
         "| Rank | Scheme | Source | QoE | Bitrate (kbps) | Stall per session (s) | Switch per chunk (Mbps) |",
         "|---|---|---|---|---|---|---|"]
    for i, (q, src, scheme, h, br, stall, sw) in enumerate(rows, 1):
        label = f"{scheme}: {PUBLISHED[scheme]}" if src == "published" else scheme
        L.append(f"| {i} | {label} | {src} | {q:.3f} +/- {h:.3f} | {br:.0f} | {stall:.2f} | {sw:.3f} |")
    L += ["", "## Same design, published vs ours (per trace)", "",
          "| Ours | Published | QoE ours | QoE published | Mean per-trace difference | Traces within 0.01 | "
          "Identical quality sequences |", "|---|---|---|---|---|---|---|"]
    for mine_name, pub in COUNTERPART.items():
        if mine_name not in mine:
            continue
        a = [mine[mine_name][t][0]["qoe"] for t in traces]
        b = [ref[pub][t][0]["qoe"] for t in traces]
        diff = [x - y for x, y in zip(a, b)]
        close = sum(abs(x) <= 0.01 for x in diff)
        same = sum(mine[mine_name][t][1][1:] == ref[pub][t][1][1:] for t in traces)
        L.append(f"| {mine_name} | {pub} | {st.mean(a):.3f} | {st.mean(b):.3f} | {st.mean(diff):+.3f} | "
                 f"{close}/{len(traces)} | {same}/{len(traces)} |")
    out_md.write_text("\n".join(L) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "sota_pensieve")
    ap.add_argument("--mpc-study", action="store_true",
                    help="only the RobustMPC decision study (results/sota_pensieve_mpc.md)")
    a = ap.parse_args()
    if not (a.repo / "src" / "baselines").is_dir():
        raise SystemExit(f"Pensieve-PPO not found in {a.repo}; see README (Reproducing published results).")
    if a.mpc_study:
        mpc_study(a.out.parent / "sota_pensieve_mpc.md", a.repo)
        return
    ref = published(a.repo)
    names = list(ours())
    with ProcessPoolExecutor(min(len(names), os.cpu_count() or 4)) as ex:
        mine = dict(ex.map(_run, [(n, a.repo) for n in names]))
    report(ref, mine, a.out.with_suffix(".md"), a.out.with_suffix(".csv"))
    print(a.out.with_suffix(".md").read_text())


if __name__ == "__main__":
    main()
