"""Train Pensieve with Pensieve-PPO's exact recipe, to check that the state
of the art on the Pensieve benchmark reproduces from scratch.

    .venv/bin/python -m abrbench.sota.train_pensieve_ppo [--epochs 155400] [--seed 0]

A re-implementation of Pensieve-PPO (torch branch, commit a1b2579, BSD-2-Clause;
src/train.py, ppo2.py, env.py and core.py), not a copy:

* environment: core.py's training environment -- a random training trace,
  a random start point in it, x U(0.9, 1.1) noise on every download time,
  48 chunks of the Envivio video, 60 s buffer cap;
* state: env.py's 6 x 8 matrix; reward: Pensieve's linear QoE;
* network: ppo2.py's actor and critic (128 units per input row, one hidden
  layer of 128, softmax clamped to [1e-4, 1 - 1e-4]);
* training: 16 agents, one video each per epoch, actions drawn with Gumbel
  noise, Monte-Carlo returns (gamma 0.99), 5 full-batch Adam steps per epoch
  (lr 1e-4) on the dual-clip PPO loss (clip 0.2, dual clip 3) + 10 x value
  MSE - entropy weight x entropy, entropy weight starting at ln 6 and moved
  towards a target entropy of 0.1 nats;
* the published model is the checkpoint from epoch 155,400.

The 16 agents run in lock-step in one process (Pensieve-PPO uses one process
per agent); that changes speed, not the algorithm. One difference is
deliberate: Pensieve-PPO picks its checkpoint by score on the *test* traces.
Here a checkpoint is picked by its score on the *training* traces, and the
test score of every checkpoint is recorded so that both choices can be
reported.

Writes models/sota/pensieve_ppo_ours.npz (the actor, in the layout
abrbench.sota.pensieve_bench.PensievePPO reads) and
results/sota_pensieve_ppo_training.md. Needs PyTorch and data/sota/pensieve-ppo.
"""

from __future__ import annotations

import argparse
import math
import time
from pathlib import Path

import numpy as np

from abrbench.sota.pensieve_bench import (BITRATES_KBPS, BUFFER_CAP_MS, DEFAULT_QUALITY, DEFAULT_REPO,
                                          DRAIN_SLEEP_MS, MODELS, PAYLOAD, REBUF_PENALTY, RTT_MS,
                                          TOTAL_CHUNKS, PensievePPO, load_sizes, load_traces, run_trace, score)

S_INFO, S_LEN, A_DIM = 6, 8, 6
FEATURES = 128
NUM_AGENTS = 16
LR = 1e-4
GAMMA = 0.99
CLIP = 0.2
DUAL_CLIP = 3.0
PPO_STEPS = 5
H_TARGET = 0.1
ACTION_EPS = 1e-4
SAVE_INTERVAL = 300
BITRATES = np.array(BITRATES_KBPS, dtype=float)


class TrainEnv:
    """core.py's training environment: random trace, random start, noise."""

    def __init__(self, traces, sizes, rng: np.random.Generator) -> None:
        self.traces, self.sizes, self.rng = traces, sizes, rng
        self.buffer_ms, self.chunk = 0.0, 0
        self._pick()

    def _pick(self) -> None:
        _, self.t, self.bw = self.traces[self.rng.integers(len(self.traces))]
        self.ptr = int(self.rng.integers(1, len(self.bw)))
        self.last_time = self.t[self.ptr - 1]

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
        delay = (delay * 1000 + RTT_MS) * self.rng.uniform(0.9, 1.1)
        rebuf = max(delay - self.buffer_ms, 0.0)
        self.buffer_ms = max(self.buffer_ms - delay, 0.0) + 4000.0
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
        buffer_s = self.buffer_ms / 1000
        self.chunk += 1
        remain = TOTAL_CHUNKS - self.chunk
        done = self.chunk >= TOTAL_CHUNKS
        if done:
            self.buffer_ms, self.chunk = 0.0, 0
            self._pick()
        nxt = [self.sizes[k][self.chunk] for k in range(A_DIM)]
        return delay, buffer_s, rebuf / 1000, size, nxt, done, remain


class Agent:
    """env.py's ABREnv: the 6 x 8 state and Pensieve's linear reward."""

    def __init__(self, env: TrainEnv) -> None:
        self.env = env

    def _update(self, q, delay, buffer_s, size, nxt, remain) -> np.ndarray:
        s = np.roll(self.state, -1, axis=1)
        s[0, -1] = BITRATES[q] / BITRATES.max()
        s[1, -1] = buffer_s / 10
        s[2, -1] = size / delay / 1000
        s[3, -1] = delay / 1000 / 10
        s[4, :A_DIM] = np.array(nxt) / 1e6
        s[5, -1] = min(remain, 48) / 48
        self.state = s
        return s

    def reset(self) -> np.ndarray:
        self.last_q = DEFAULT_QUALITY
        self.state = np.zeros((S_INFO, S_LEN))
        delay, buffer_s, _, size, nxt, _, remain = self.env.get_chunk(DEFAULT_QUALITY)
        return self._update(DEFAULT_QUALITY, delay, buffer_s, size, nxt, remain)

    def step(self, q: int):
        delay, buffer_s, rebuf, size, nxt, done, remain = self.env.get_chunk(q)
        reward = BITRATES[q] / 1000 - REBUF_PENALTY * rebuf - abs(BITRATES[q] - BITRATES[self.last_q]) / 1000
        self.last_q = q
        return self._update(q, delay, buffer_s, size, nxt, remain), reward, done


def networks():
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    class Body(nn.Module):
        def __init__(self, out: int, head: str) -> None:
            super().__init__()
            self.fc1_actor = nn.Linear(1, FEATURES)
            self.fc2_actor = nn.Linear(1, FEATURES)
            self.conv1_actor = nn.Linear(S_LEN, FEATURES)
            self.conv2_actor = nn.Linear(S_LEN, FEATURES)
            self.conv3_actor = nn.Linear(A_DIM, FEATURES)
            self.fc3_actor = nn.Linear(1, FEATURES)
            self.fc4_actor = nn.Linear(FEATURES * S_INFO, FEATURES)
            setattr(self, head, nn.Linear(FEATURES, out))
            self.head = head

        def forward(self, x):
            parts = [F.relu(self.fc1_actor(x[:, 0:1, -1])), F.relu(self.fc2_actor(x[:, 1:2, -1])),
                     F.relu(self.conv1_actor(x[:, 2, :])), F.relu(self.conv2_actor(x[:, 3, :])),
                     F.relu(self.conv3_actor(x[:, 4, :A_DIM])), F.relu(self.fc3_actor(x[:, 5:6, -1]))]
            return getattr(self, self.head)(F.relu(self.fc4_actor(torch.cat(parts, 1))))

    class Actor(Body):
        def __init__(self) -> None:
            super().__init__(A_DIM, "pi_head")

        def forward(self, x):
            return torch.clamp(torch.softmax(super().forward(x), dim=-1), ACTION_EPS, 1 - ACTION_EPS)

    return Actor(), Body(1, "val_head")


def export(actor) -> dict[str, np.ndarray]:
    return {k: v.detach().numpy().astype(np.float64) for k, v in actor.state_dict().items()}


def evaluate(params, traces, sizes, sample: bool) -> float:
    """Mean per-trace QoE in the fixed (test) environment, as test.py scores it."""
    algo = PensievePPO.__new__(PensievePPO)
    algo.w, algo.sample, algo.rng = params, sample, np.random.default_rng(42)
    return float(np.mean([score(run_trace(algo, t, bw, sizes))["qoe"] for _, t, bw in traces]))


def main() -> None:
    import torch
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--epochs", type=int, default=155_400, help="155,400 = the published checkpoint")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    ap.add_argument("--out", type=Path, default=MODELS / "pensieve_ppo_ours.npz")
    ap.add_argument("--report", type=Path, default=Path("results/sota_pensieve_ppo_training.md"))
    args = ap.parse_args()
    torch.manual_seed(args.seed)
    torch.set_num_threads(1)
    rng = np.random.default_rng(args.seed)

    train = load_traces(args.repo / "src" / "train")
    test = load_traces(args.repo / "src" / "test")
    sizes = load_sizes(args.repo)
    agents = [Agent(TrainEnv(train, sizes, np.random.default_rng(rng.integers(1 << 62)))) for _ in range(NUM_AGENTS)]
    actor, critic = networks()
    opt = torch.optim.Adam(list(actor.parameters()) + list(critic.parameters()), lr=LR)
    ent_w = math.log(A_DIM)
    curve, best, best_params = [], -float("inf"), None
    t0 = time.time()

    for epoch in range(args.epochs + 1):
        if epoch % SAVE_INTERVAL == 0 or epoch == args.epochs:
            params = export(actor)
            tr = evaluate(params, train, sizes, sample=True)
            te_s = evaluate(params, test, sizes, sample=True)
            te_g = evaluate(params, test, sizes, sample=False)
            curve.append((epoch, tr, te_s, te_g, ent_w))
            if tr > best:
                best, best_params, best_epoch = tr, params, epoch
            if epoch % (SAVE_INTERVAL * 20) == 0 or epoch == args.epochs:
                print(f"epoch {epoch:6d}  train {tr:.3f}  test sampled {te_s:.3f} greedy {te_g:.3f}  "
                      f"entropy weight {ent_w:.3f}  ({time.time() - t0:.0f} s)", flush=True)
                np.savez_compressed(args.out, **best_params)
                write_report(args, curve, best_epoch, time.time() - t0)
        if epoch == args.epochs:
            break

        # One video per agent, all agents in lock-step.
        states = [a.reset() for a in agents]
        live = list(range(NUM_AGENTS))
        S, A, P, R = ([[] for _ in agents] for _ in range(4))
        while live:
            with torch.no_grad():
                probs = actor(torch.tensor(np.stack([states[i] for i in live]), dtype=torch.float32)).numpy()
            still = []
            for row, i in enumerate(live):
                p = probs[row].astype(np.float64)
                q = int(np.argmax(np.log(p) + agents[i].env.rng.gumbel(size=A_DIM)))
                S[i].append(states[i]); A[i].append(q); P[i].append(probs[row])
                states[i], r, done = agents[i].step(q)
                R[i].append(r)
                if not done:
                    still.append(i)
            live = still
        # Monte-Carlo returns; every video ends, so ppo2.compute_v's terminal case.
        V = []
        for r in R:
            ret = np.zeros(len(r))
            ret[-1] = r[-1]
            for t in range(len(r) - 2, -1, -1):
                ret[t] = r[t] + GAMMA * ret[t + 1]
            V.append(ret)
        s_b = torch.tensor(np.concatenate([np.stack(s) for s in S]), dtype=torch.float32)
        a_b = torch.nn.functional.one_hot(torch.tensor(np.concatenate(A)), A_DIM).float()
        p_b = torch.tensor(np.concatenate([np.stack(p) for p in P]), dtype=torch.float32)
        v_b = torch.tensor(np.concatenate(V), dtype=torch.float32)[:, None]
        for _ in range(PPO_STEPS):
            pi, val = actor(s_b), critic(s_b)
            adv = v_b - val.detach()
            ratio = (pi * a_b).sum(1, keepdim=True) / (p_b * a_b).sum(1, keepdim=True)
            ppo = torch.min(ratio * adv, torch.clamp(ratio, 1 - CLIP, 1 + CLIP) * adv)
            dual = torch.where(adv < 0, torch.max(ppo, DUAL_CLIP * adv), ppo)
            entropy = (-pi * torch.log(pi)).sum(1, keepdim=True)
            loss = -dual.mean() + 10.0 * torch.nn.functional.mse_loss(val, v_b) - ent_w * entropy.mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
        h = float((-(torch.log(p_b) * p_b).sum(1)).mean())
        ent_w = max(ent_w - LR * (h - H_TARGET) * 0.1 * PPO_STEPS, 1e-2)

    np.savez_compressed(args.out, **best_params)
    write_report(args, curve, best_epoch, time.time() - t0)
    print(f"Kept epoch {best_epoch}; actor: {args.out}")


def write_report(args, curve, best_epoch: int, secs: float) -> None:
    by = {c[0]: c for c in curve}
    b = by[best_epoch]
    test_best = max(curve, key=lambda c: c[2])
    last = curve[-1]
    lines = [f"# Pensieve-PPO recipe, trained here (seed {args.seed})", "",
             f"{last[0]:,} of {args.epochs:,} epochs × {NUM_AGENTS} videos on Pensieve-PPO's 127 training traces "
             f"({secs / 3600:.1f} h, one process). QoE is Pensieve's per-chunk reward averaged over a trace, then "
             "over traces. *Sampled*: actions drawn with Gumbel noise (seed 42), as Pensieve-PPO's test.py does; "
             "*greedy*: the most likely quality.", "",
             "| Checkpoint choice | Epoch | Training traces (sampled) | Test (sampled) | Test (greedy) |",
             "|---|---|---|---|---|",
             f"| Best on the training traces (used) | {b[0]:,} | {b[1]:.3f} | **{b[2]:.3f}** | {b[3]:.3f} |",
             f"| Best on the test traces (Pensieve-PPO's choice) | {test_best[0]:,} | {test_best[1]:.3f} | "
             f"{test_best[2]:.3f} | {test_best[3]:.3f} |",
             f"| Last | {last[0]:,} | {last[1]:.3f} | {last[2]:.3f} | {last[3]:.3f} |", "",
             "Published: Pensieve-PPO's model (epoch 155,400) 0.986 (sampled, its log); run here 0.982.", "",
             "| Epoch | Training (sampled) | Test (sampled) | Test (greedy) | Entropy weight |", "|---|---|---|---|---|"]
    step = max(1, len(curve) // 40)
    rows = curve[::step] + ([curve[-1]] if (len(curve) - 1) % step else [])
    lines += [f"| {c[0]:,} | {c[1]:.3f} | {c[2]:.3f} | {c[3]:.3f} | {c[4]:.3f} |" for c in rows]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
