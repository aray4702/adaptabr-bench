"""NumPy inference for the small MLPs trained in abrbench.learned."""

from __future__ import annotations

from pathlib import Path

import numpy as np

MODELS_DIR = Path(__file__).resolve().parent.parent.parent / "models"


class MLP:
    """Dense layers with ReLU between them; weights from an .npz written by
    `save_mlp` (keys W0, b0, W1, b1, ...; optional mean/std input scaling)."""

    def __init__(self, params: dict[str, np.ndarray]) -> None:
        self.layers = []
        k = 0
        while f"W{k}" in params:
            self.layers.append((params[f"W{k}"].astype(np.float64), params[f"b{k}"].astype(np.float64)))
            k += 1
        self.mean = params.get("mean")
        self.std = params.get("std")

    @classmethod
    def load(cls, path: str | Path) -> "MLP":
        with np.load(path) as f:
            return cls({k: f[k] for k in f.files})

    def __call__(self, x: np.ndarray) -> np.ndarray:
        if self.mean is not None:
            x = (x - self.mean) / self.std
        for i, (w, b) in enumerate(self.layers):
            x = x @ w + b
            if i < len(self.layers) - 1:
                np.maximum(x, 0.0, out=x)
        return x


def softmax(z: np.ndarray, axis: int = -1) -> np.ndarray:
    z = z - z.max(axis=axis, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=axis, keepdims=True)


class ConvPolicy:
    """Pensieve's original actor structure, NumPy inference: 1-D convolutions
    (kernel 4, F filters, ReLU) over the throughput, download-time and
    next-size vectors, one dense layer over the scalar inputs, then a hidden
    dense layer and the output layer. Weights from an .npz with arch = "conv"
    (see abrbench/learned/train_pensieve.py). `slices` gives, for the state
    vector, the (start, end) of each convolved block; the rest are scalars."""

    def __init__(self, params: dict[str, np.ndarray]) -> None:
        self.p = {k: v.astype(np.float64) for k, v in params.items() if k not in ("arch", "slices")}
        self.slices = [tuple(int(v) for v in row) for row in params["slices"]]
        conv_idx = {i for a, b in self.slices for i in range(a, b)}
        self.scalar_idx = None
        self._conv_idx = conv_idx

    def __call__(self, x: np.ndarray) -> np.ndarray:
        x = np.atleast_2d(x)
        if self.scalar_idx is None:
            self.scalar_idx = [i for i in range(x.shape[1]) if i not in self._conv_idx]
        parts = []
        for j, (a, b) in enumerate(self.slices):
            seg = x[:, a:b]
            k = self.p[f"cW{j}"].shape[0]  # (kernel, filters)
            win = np.stack([seg[:, i:i + k] for i in range(seg.shape[1] - k + 1)], axis=1)  # (B, L', k)
            h = np.maximum(win @ self.p[f"cW{j}"] + self.p[f"cb{j}"], 0.0)  # (B, L', F)
            parts.append(h.transpose(0, 2, 1).reshape(len(x), -1))  # torch flatten order: (F, L')
        parts.append(np.maximum(x[:, self.scalar_idx] @ self.p["sW"] + self.p["sb"], 0.0))
        h = np.maximum(np.concatenate(parts, axis=1) @ self.p["W0"] + self.p["b0"], 0.0)
        return h @ self.p["W1"] + self.p["b1"]


def load_policy(path: str | Path):
    """An MLP or a ConvPolicy, depending on what the file holds."""
    with np.load(path) as f:
        params = {k: f[k] for k in f.files}
    if "arch" in params and str(params["arch"]) == "conv":
        return ConvPolicy(params)
    return MLP(params)
