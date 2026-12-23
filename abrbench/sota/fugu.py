"""Fugu (Yan et al., NSDI 2020): Puffer's learned transmission-time predictor
(TTP) with its stochastic MPC, re-implemented from StanfordSNR/puffer
(commit 24348bb; src/abr/puffer.cc, puffer_ttp.cc, src/scripts/ttp.py, read
2026-12-22; that repository has no licence file, so its code was read and
re-implemented, not copied).

Fugu needs the server's TCP statistics (delivery rate, congestion window,
packets in flight, minimum and smoothed RTT) for every chunk, so it runs only
in the packet-level layer, where the segment server reads them from the
kernel (TCP_INFO) as Puffer's server does.

Decision (puffer.cc ``Puffer::select_video_format``):

* For each of the next ``H`` = min(5, chunks left) chunks and each quality,
  the TTP of that lookahead step gives a distribution over the chunk's
  transmission time in 21 bins of 0.5 s (bin k ~ k x 0.5 s; bin 20 = 10 s or
  more). Probabilities under 1e-5 are dropped; the mass of the dropped and
  the last bin goes to "10 s or more". A quality whose chunk would finish
  within 10 s with probability under 0.5 is banned; if every quality of a
  step is banned, the smallest chunk is allowed with all its mass at 10 s.
* Dynamic programming over (step, buffer in 0.5 s units, quality): the value
  of sending quality q' next is the utility of the current quality, minus
  the switch penalty |u(q) - u(q')|, plus the expectation over the
  transmission-time bins of the next state's value minus the rebuffer
  penalty x stall. The buffer after a chunk is max(buffer - time, 0) + chunk
  duration, capped at the player's buffer limit. The first decision has no
  switch penalty.
* Utility: Puffer uses SSIM (dB) with rebuffer penalty 20 per second. The
  bench has no SSIM, so the planner uses the bench's QoE instead, as every
  other algorithm here does: utility = bitrate (Mbps), switch penalty
  1 per Mbps, rebuffer penalty = top bitrate in Mbps per second.

TTP input (puffer_ttp.cc ``reinit_sending_time``, 62 numbers): for each of
the 8 past chunks, oldest first, the TCP statistics when it was sent
(delivery rate in packets/s, cwnd, packets in flight, min RTT s, RTT s), its
size in packets (1,500 bytes) and its transmission time (s); missing history
repeats the oldest chunk (with size and time 0 if there is none); then the
current TCP statistics and the candidate chunk size. One 62-64-64-21 network
per lookahead step, inputs standardised with the training mean and standard
deviation, trained with cross-entropy (ttp.py: Adam lr 1e-4, weight decay
1e-4, batch 32).

Here the "current" TCP statistics at a decision are the ones the server
read as it finished sending the previous chunk (Puffer reads them on the
server at the decision; a client-side player learns them only with the
chunk). Transmission time is the client's request-to-last-byte time.
"""

from __future__ import annotations

import math
from collections import deque
from pathlib import Path

import numpy as np

from abrbench.algorithms.base import ABRAlgorithm
from abrbench.types import Decision, Observation

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "models" / "sota" / "fugu_ttp_insitu.npz"
PKT = 1500
PAST, HORIZON, DIM_IN, N_BINS = 8, 5, 62, 21
UNIT = 0.5  # seconds per bin and per buffer unit
ST_PROB_EPS = 1e-5
BAN_PROB = 0.5


def discretize(seconds: float) -> int:
    """puffer.cc discretize_buffer: round to the nearest 0.5 s unit."""
    return int((seconds + UNIT * 0.5) / UNIT)


def tcp_features(info: dict | None) -> list[float]:
    """Server TCP_INFO in TTP units: delivery rate (packets/s), cwnd
    (packets), packets in flight, min RTT (s), RTT (s)."""
    if not info:
        return [0.0, 0.0, 0.0, 0.0, 0.0]
    return [info["delivery_rate"] / PKT, float(info["cwnd"]), float(info["in_flight"]),
            info["min_rtt_us"] / 1e6, info["rtt_us"] / 1e6]


def ttp_inputs(past: list[tuple[list[float], float, float]], current_tcp: list[float],
               sizes_bytes) -> np.ndarray:
    """One 62-number row per candidate size. `past`: oldest first, up to 8
    (tcp features at send, size in packets, transmission time s)."""
    rows = []
    if not past:
        hist = []
        for _ in range(PAST):
            hist += current_tcp + [0.0, 0.0]
    else:
        padded = [past[0]] * (PAST - len(past)) + list(past[-PAST:])
        hist = []
        for tcp, size, trans in padded:
            hist += list(tcp) + [size, trans]
    base = hist + list(current_tcp)
    for s in np.asarray(sizes_bytes, dtype=float).ravel():
        rows.append(base + [s / PKT])
    return np.array(rows, dtype=np.float64)


class TTP:
    """The five TTP networks, in NumPy (weights from train_ttp)."""

    def __init__(self, path: Path = MODEL) -> None:
        w = np.load(path)
        self.steps = []
        for i in range(HORIZON):
            layers = [(w[f"s{i}_w{k}"], w[f"s{i}_b{k}"]) for k in range(3)]
            self.steps.append((w[f"s{i}_mean"], w[f"s{i}_std"], layers))

    def probs(self, step: int, x: np.ndarray) -> np.ndarray:
        mean, std, layers = self.steps[step]
        h = (x - mean) / std
        for k, (W, b) in enumerate(layers):
            h = h @ W.T + b
            if k < len(layers) - 1:
                h = np.maximum(h, 0.0)
        z = h - h.max(axis=1, keepdims=True)
        p = np.exp(z)
        return p / p.sum(axis=1, keepdims=True)


def sending_time_probs(raw: np.ndarray, sizes_bytes) -> tuple[np.ndarray, np.ndarray]:
    """puffer_ttp.cc: drop tiny probabilities, put the rest of the mass in the
    last bin, ban qualities likely to take 10 s or more. Returns (probs, ban)."""
    p = np.where(raw[:, :N_BINS - 1] < ST_PROB_EPS, 0.0, raw[:, :N_BINS - 1])
    good = p.sum(axis=1)
    probs = np.concatenate([p, (1.0 - good)[:, None]], axis=1)
    ban = good < BAN_PROB
    if ban.all():  # deal_all_ban: the smallest chunk, certainly slow
        j = int(np.argmin(np.asarray(sizes_bytes, dtype=float)))
        ban[j] = False
        probs[j] = 0.0
        probs[j, -1] = 1.0
    return probs, ban


def plan(probs: np.ndarray, ban: np.ndarray, utility: np.ndarray, current_utility: float | None,
         buffer_s: float, chunk_s: float, max_buffer_s: float, rebuffer_coeff: float,
         diff_coeff: float = 1.0) -> int:
    """puffer.cc update_value / get_qvalue. probs[i][q][st], ban[i][q] and
    utility[i][q] for lookahead steps i = 0..H-1 (step i is the chunk i + 1
    ahead). Returns the quality for the next chunk."""
    H, Q = utility.shape
    dis_chunk = discretize(chunk_s)
    dis_max = discretize(max_buffer_s)
    b0 = min(dis_max, discretize(buffer_s))
    st = np.arange(N_BINS)
    nb = np.arange(dis_max + 1)
    # value[i][b][q]: value of having just sent quality q at step i with buffer b
    value = np.repeat(utility[H - 1][None, :], dis_max + 1, axis=0)  # step H (last chunk sent)
    # next buffer and stall for each (buffer, bin)
    rebuf = st[None, :] - nb[:, None]
    nxt = np.minimum(np.maximum(-rebuf, 0) + dis_chunk, dis_max)
    stall = np.maximum(rebuf, 0) * UNIT
    for i in range(H - 1, -1, -1):
        # q-value of (buffer b, current q, next q') at step i, choosing chunk i
        p = probs[i]  # [q', st]
        future = value[nxt]  # [b, st, q']
        exp_v = np.einsum("qs,bsq->bq", p, future) - rebuffer_coeff * (stall @ p.T)  # [b, q']
        if i == 0:
            u_cur = 0.0 if current_utility is None else current_utility
            diff = 0.0 if current_utility is None else diff_coeff * np.abs(u_cur - utility[0])
            qv = u_cur - diff + exp_v[b0]
            qv = np.where(ban[0], -np.inf, qv)
            return int(np.argmax(qv))
        u = utility[i - 1]  # utility of the current (step i - 1) quality q
        qv = u[None, :, None] - diff_coeff * np.abs(u[:, None] - utility[i][None, :])[None] + exp_v[:, None, :]
        qv = np.where(ban[i][None, None, :], -np.inf, qv)
        value = qv.max(axis=2)  # [b, q]
    return 0


class Fugu(ABRAlgorithm):
    """Fugu for the packet-level player: TTP with TCP statistics + Puffer's
    stochastic MPC. Needs ``observe_transport`` after every download."""

    name, version = "fugu", "1"

    def __init__(self, model: Path = MODEL, max_buffer_s: float = 60.0) -> None:
        self.ttp = TTP(model)
        self.max_buffer_s = max_buffer_s
        self.reset()

    def reset(self) -> None:
        self.past: deque = deque(maxlen=PAST)
        self.current_tcp: list[float] = tcp_features(None)

    def observe_transport(self, record, send_info: dict | None, end_info: dict | None) -> None:
        trans = record.ttfb_s + record.transfer_time_s
        self.past.append((tcp_features(send_info), record.size_bytes / PKT, trans))
        self.current_tcp = tcp_features(end_info)

    def decide(self, obs: Observation) -> Decision:
        H = min(HORIZON, obs.segments_remaining or HORIZON)
        Q = len(obs.bitrates_bps)
        mbps = np.array(obs.bitrates_bps, dtype=float) / 1e6
        probs = np.zeros((H, Q, N_BINS))
        ban = np.zeros((H, Q), dtype=bool)
        past = list(self.past)
        for i in range(H):
            sizes = [obs.segment_size(i, q) for q in range(Q)]
            raw = self.ttp.probs(i, ttp_inputs(past, self.current_tcp, sizes))
            probs[i], ban[i] = sending_time_probs(raw, sizes)
        utility = np.repeat(mbps[None, :], H, axis=0)
        current = mbps[obs.last_quality] if obs.last_quality is not None and obs.history else None
        q = plan(probs, ban, utility, current, obs.buffer_s, obs.segment_duration_s, self.max_buffer_s,
                 rebuffer_coeff=mbps[-1])
        return Decision(q)


# ---- in-situ training data (packet-level sessions) -----------------------

def session_rows(chunks: list[dict]) -> list[tuple[np.ndarray, np.ndarray]]:
    """ttp.py prepare_input_output for one session's chunks (in order; each
    with tcp_send, tcp_end, size, trans). Per lookahead step: inputs, targets."""
    out = [([], []) for _ in range(HORIZON)]
    for j in range(len(chunks)):
        past = [(tcp_features(c["tcp_send"]), c["size"] / PKT, c["trans"]) for c in chunks[max(0, j - PAST):j]]
        # The TCP state the player knows when it decides chunk j: the end of chunk j - 1
        # (none yet before the first chunk). Puffer's server-side player reads the socket
        # as it sends chunk j; a client-side decision cannot.
        current = tcp_features(chunks[j - 1]["tcp_end"]) if j > 0 else tcp_features(None)
        for step in range(HORIZON):
            if j + step < len(chunks):
                c = chunks[j + step]
                out[step][0].append(ttp_inputs(past, current, [c["size"]])[0])
                out[step][1].append(c["trans"])
    return [(np.array(x), np.array(y)) for x, y in out]


def target_bins(seconds: np.ndarray) -> np.ndarray:
    """ttp.py discretize_output: nearest 0.5 s, capped at bin 20."""
    return np.clip(np.floor((seconds + 0.5 * UNIT) / UNIT).astype(int), 0, N_BINS - 1)


def train_ttp(rows_per_step, epochs: int = 500, seed: int = 0) -> dict[str, np.ndarray]:
    """Five networks as ttp.py trains them; returns NumPy weights."""
    import torch
    out = {}
    for step, (x, y) in enumerate(rows_per_step):
        torch.manual_seed(seed + step)
        rng = np.random.default_rng(seed + step)
        mean, std = x.mean(0), x.std(0)
        std[std == 0] = 1.0
        X = torch.from_numpy((x - mean) / std)
        Y = torch.from_numpy(target_bins(y))
        model = torch.nn.Sequential(torch.nn.Linear(DIM_IN, 64), torch.nn.ReLU(), torch.nn.Linear(64, 64),
                                    torch.nn.ReLU(), torch.nn.Linear(64, N_BINS)).double()
        opt = torch.optim.Adam(model.parameters(), lr=1e-4, weight_decay=1e-4)
        loss_fn = torch.nn.CrossEntropyLoss()
        for _ in range(epochs):
            perm = torch.from_numpy(rng.permutation(len(Y)))
            for i in range(0, len(perm), 32):
                b = perm[i:i + 32]
                loss = loss_fn(model(X[b]), Y[b])
                opt.zero_grad()
                loss.backward()
                opt.step()
        lin = [m for m in model if isinstance(m, torch.nn.Linear)]
        for k, m in enumerate(lin):
            out[f"s{step}_w{k}"] = m.weight.detach().numpy()
            out[f"s{step}_b{k}"] = m.bias.detach().numpy()
        out[f"s{step}_mean"], out[f"s{step}_std"] = mean, std
    return out


def expected_time(probs: np.ndarray) -> np.ndarray:
    centres = np.array([0.25 * UNIT] + [k * UNIT for k in range(1, N_BINS)])
    return probs @ centres


__all__ = ["Fugu", "TTP", "plan", "sending_time_probs", "ttp_inputs", "session_rows", "train_ttp", "math"]
