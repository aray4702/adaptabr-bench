"""Train the Pensieve-style policy with PPO in the simulator.

    .venv/bin/python -m abrbench.learned.train_pensieve [--iters 3000] [--episodes 64] [--seed 0]

Each iteration plays `--episodes` sessions on the training split
(abrbench.splits: random training network, behaviour of any mode, training
seed), sampling qualities from the current policy, then updates the policy
and a value network with PPO. Every 25 iterations the greedy policy is scored
on the validation split, and the best one is kept. Only the policy
(models/pensieve.npz) and a short report (results/pensieve_training.md) are
written.

Needs PyTorch (training only; the policy runs with NumPy).
"""

from __future__ import annotations

import argparse
import random
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.learned.nn import MODELS_DIR, MLP, softmax
from abrbench.learned.pensieve import N_Q, STATE_DIM, segment_rewards, state
from abrbench.scenarios import BEHAVIOURS, NETWORKS
from abrbench.sim.metrics import compute_metrics
from abrbench.sim.player import default_config, run_session
from abrbench.splits import seed_for, train_networks
from abrbench.types import Decision, Observation

REWARD_SCALE = 0.1


class Sampler(ABRAlgorithm):
    name, version = "pensieve_sampler", "1"

    def __init__(self, actor: MLP, rng: random.Random | None) -> None:
        self.actor, self.rng = actor, rng
        self.states, self.actions, self.logps = [], [], []

    def decide(self, obs: Observation) -> Decision:
        s = state(obs)
        p = softmax(self.actor(s[None, :])[0])
        a = int(np.argmax(p)) if self.rng is None else self.rng.choices(range(N_Q), weights=p)[0]
        self.states.append(s)
        self.actions.append(a)
        self.logps.append(float(np.log(max(p[a], 1e-12))))
        return Decision(a)


def _session(task, actor: MLP, rng):
    net_name, mode_beh, seed = task
    content, events, overrides = BEHAVIOURS[mode_beh].build(seed)
    config = default_config(content.mode, content.videos[0].segment_duration_s, **overrides)
    agent = Sampler(actor, rng)
    log = run_session(agent, content, NETWORKS[net_name].build(seed), config=config, events=events, seed=seed)
    return agent, log


def rollout(args):
    params, tasks, seed = args
    actor, rng = MLP(params), random.Random(seed)
    out = []
    for task in tasks:
        agent, log = _session(task, actor, rng)
        rewards = segment_rewards(log)
        n = min(len(rewards), len(agent.actions))
        if n:
            out.append((np.array(agent.states[:n]), np.array(agent.actions[:n]), np.array(agent.logps[:n]),
                        np.array(rewards[:n]) * REWARD_SCALE))
    return out


def validate(args):
    params, tasks = args
    actor = MLP(params)
    return [compute_metrics(_session(t, actor, None)[1]).qoe for t in tasks]


def mlp(sizes):
    import torch
    layers = []
    for i in range(len(sizes) - 1):
        layers.append(torch.nn.Linear(sizes[i], sizes[i + 1]))
        if i < len(sizes) - 2:
            layers.append(torch.nn.ReLU())
    return torch.nn.Sequential(*layers)


def export(model) -> dict[str, np.ndarray]:
    import torch
    lin = [m for m in model if isinstance(m, torch.nn.Linear)]
    out = {}
    for i, layer in enumerate(lin):
        out[f"W{i}"] = layer.weight.detach().numpy().T.astype(np.float32)
        out[f"b{i}"] = layer.bias.detach().numpy().astype(np.float32)
    return out


def main() -> None:
    import torch
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iters", type=int, default=3000)
    ap.add_argument("--episodes", type=int, default=64)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0,
                    help="sets initial weights, which sessions are played and the sampled actions")
    ap.add_argument("--out", default=str(MODELS_DIR / "pensieve.npz"))
    ap.add_argument("--report", default="results/pensieve_training.md")
    args = ap.parse_args()
    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)

    actor, critic = mlp([STATE_DIM, 128, 128, N_Q]), mlp([STATE_DIM, 128, 128, 1])
    opt = torch.optim.Adam(list(actor.parameters()) + list(critic.parameters()), lr=3e-4)
    nets, behs = train_networks(), list(BEHAVIOURS)
    val_tasks = [(n, b, seed_for(n, "val", 0)) for n in nets for b in behs]
    gamma, lam, clip = 0.99, 0.95, 0.2
    best, best_params, curve = -float("inf"), None, []
    t0 = time.time()

    with ProcessPoolExecutor(args.workers) as pool:
        for it in range(args.iters + 1):
            if it % 25 == 0:
                params = export(actor)
                chunks = [val_tasks[i::args.workers] for i in range(args.workers)]
                qoes = [q for part in pool.map(validate, [(params, c) for c in chunks]) for q in part]
                val = float(np.mean(qoes))
                curve.append((it, val))
                if val > best:
                    best, best_params = val, params
                print(f"iter {it:4d}  validation mean QoE {val:+.3f}  best {best:+.3f}  ({time.time() - t0:.0f} s)")
            if it == args.iters:
                break
            params = export(actor)
            tasks = [(n, b, seed_for(n, "train", rng.randrange(5000)))
                     for n, b in ((rng.choice(nets), rng.choice(behs)) for _ in range(args.episodes))]
            jobs = [(params, tasks[i::args.workers], rng.randrange(1 << 30)) for i in range(args.workers)]
            episodes = [e for part in pool.map(rollout, jobs) for e in part]

            s_all, a_all, lp_all, adv_all, ret_all = [], [], [], [], []
            with torch.no_grad():
                for s, a, lp, r in episodes:
                    v = critic(torch.tensor(s, dtype=torch.float32)).squeeze(1).numpy()
                    adv = np.zeros(len(r))
                    gae = 0.0
                    for t in range(len(r) - 1, -1, -1):
                        nxt = v[t + 1] if t + 1 < len(r) else 0.0
                        gae = r[t] + gamma * nxt - v[t] + gamma * lam * gae
                        adv[t] = gae
                    s_all.append(s); a_all.append(a); lp_all.append(lp)
                    adv_all.append(adv); ret_all.append(adv + v)
            S = torch.tensor(np.concatenate(s_all), dtype=torch.float32)
            A = torch.tensor(np.concatenate(a_all))
            LP = torch.tensor(np.concatenate(lp_all), dtype=torch.float32)
            ADV = torch.tensor(np.concatenate(adv_all), dtype=torch.float32)
            RET = torch.tensor(np.concatenate(ret_all), dtype=torch.float32)
            ADV = (ADV - ADV.mean()) / (ADV.std() + 1e-8)
            ent_coef = 0.03 + (0.003 - 0.03) * it / args.iters

            for _ in range(4):
                perm = torch.randperm(len(A))
                for i in range(0, len(perm), 1024):
                    b = perm[i:i + 1024]
                    logits = actor(S[b])
                    dist = torch.distributions.Categorical(logits=logits)
                    ratio = torch.exp(dist.log_prob(A[b]) - LP[b])
                    pg = -torch.min(ratio * ADV[b], torch.clamp(ratio, 1 - clip, 1 + clip) * ADV[b]).mean()
                    vloss = ((critic(S[b]).squeeze(1) - RET[b]) ** 2).mean()
                    loss = pg + 0.5 * vloss - ent_coef * dist.entropy().mean()
                    opt.zero_grad()
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(list(actor.parameters()) + list(critic.parameters()), 0.5)
                    opt.step()

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.out, **best_params)
    lines = [f"# Pensieve-style policy: training (seed {args.seed})", "",
             f"PPO, {args.iters} iterations × {args.episodes} sessions on the training split "
             f"({time.time() - t0:.0f} s on {args.workers} workers). Validation: greedy policy on "
             f"{len(val_tasks)} validation sessions (every training network × behaviour); mean QoE "
             "averages across modes, so use it only to compare checkpoints.", "",
             "| Iteration | Validation mean QoE |", "|---|---|"]
    lines += [f"| {i} | {v:+.3f} |" for i, v in curve]
    lines += ["", f"Kept: the best checkpoint, validation mean QoE {best:+.3f}."]
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text("\n".join(lines) + "\n")
    print(f"Policy: {args.out}; best validation mean QoE {best:+.3f}")


if __name__ == "__main__":
    main()
