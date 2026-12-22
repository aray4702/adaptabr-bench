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
