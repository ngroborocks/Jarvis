"""Classification head: multinomial logistic regression in plain numpy.

Small on purpose — a few thousand parameters over a 384/768-dim embedding —
so it trains in seconds on the trace log and runs in well under a millisecond.
Persisted as an .npz next to this file (router/head.npz, untracked) plus the
label order; `Head.load_default()` returns None when no file exists, which the
package treats as "untrained".
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np

from . import BUCKETS

DEFAULT_PATH = Path(__file__).resolve().parent / "head.npz"


class Head:
    def __init__(self, labels=BUCKETS):
        self.labels = tuple(labels)
        self.W = None          # (dim, n_labels)
        self.b = None          # (n_labels,)
        self.trained = False
        self.meta: dict = {}

    # ---- inference --------------------------------------------------------
    def predict_proba(self, X) -> np.ndarray:
        X = np.asarray(X, dtype=np.float32)
        if not self.trained or self.W is None:
            p = np.zeros((X.shape[0], len(self.labels)), dtype=np.float32)
            p[:, self.labels.index("standard")] = 1.0
            return p
        z = X @ self.W + self.b
        z = z - z.max(axis=1, keepdims=True)
        e = np.exp(z)
        return e / e.sum(axis=1, keepdims=True)

    def predict(self, X) -> list[str]:
        return [self.labels[i] for i in self.predict_proba(X).argmax(axis=1)]

    # ---- training ---------------------------------------------------------
    def fit(self, X, y: list[str], *, epochs: int = 300, lr: float = 0.5,
            l2: float = 1e-3, seed: int = 3407) -> dict:
        """Full-batch gradient descent on cross-entropy. Returns training stats.
        Refuses to mark itself trained with fewer than 2 classes present."""
        X = np.asarray(X, dtype=np.float32)
        idx = np.array([self.labels.index(l) for l in y])
        n, d = X.shape
        k = len(self.labels)
        if n == 0 or len(set(idx.tolist())) < 2:
            self.trained = False
            self.meta = {"n": int(n), "classes_present": sorted(set(y)),
                         "note": "not trained: need >=2 classes"}
            return self.meta
        rng = np.random.default_rng(seed)
        W = rng.normal(0, 0.01, size=(d, k)).astype(np.float32)
        b = np.zeros(k, dtype=np.float32)
        Y = np.zeros((n, k), dtype=np.float32)
        Y[np.arange(n), idx] = 1.0
        # class-balance weights so a lopsided trace log doesn't collapse to one bucket
        counts = np.maximum(Y.sum(axis=0), 1.0)
        w = (n / (k * counts))[idx][:, None]
        loss = float("nan")
        for _ in range(epochs):
            z = X @ W + b
            z = z - z.max(axis=1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(axis=1, keepdims=True)
            loss = float(-(w * Y * np.log(p + 1e-9)).sum() / n + l2 * (W * W).sum())
            g = (p - Y) * w / n
            W -= lr * (X.T @ g + 2 * l2 * W)
            b -= lr * g.sum(axis=0)
        self.W, self.b, self.trained = W, b, True
        acc = float((self.predict(X) == np.array(y)).mean())
        self.meta = {"n": int(n), "dim": int(d), "epochs": epochs, "loss": round(loss, 4),
                     "train_acc": round(acc, 4),
                     "class_counts": {l: int(c) for l, c in zip(self.labels, counts)}}
        return self.meta

    # ---- persistence ------------------------------------------------------
    def save(self, path: Path = DEFAULT_PATH) -> Path:
        path = Path(path)
        np.savez(path, W=self.W if self.W is not None else np.zeros((0, 0)),
                 b=self.b if self.b is not None else np.zeros(0),
                 trained=np.array(self.trained),
                 labels=np.array(self.labels), meta=np.array(json.dumps(self.meta)))
        return path

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> "Head":
        with np.load(Path(path), allow_pickle=False) as z:
            h = cls(labels=tuple(str(l) for l in z["labels"]))
            h.trained = bool(z["trained"])
            if h.trained:
                h.W, h.b = z["W"].astype(np.float32), z["b"].astype(np.float32)
            try:
                h.meta = json.loads(str(z["meta"]))
            except Exception:
                h.meta = {}
        return h

    @classmethod
    def load_default(cls) -> "Head | None":
        p = Path(os.getenv("JARVIS_ROUTER_HEAD", str(DEFAULT_PATH)))
        return cls.load(p) if p.exists() else None
