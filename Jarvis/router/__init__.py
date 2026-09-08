"""Router scaffold (v6 direction) — a CLASSIFIER, not an LLM. NOT WIRED.

Predicts a complexity bucket for an utterance — trivial / standard /
long-horizon — never a step count. Features are the skill cache's sentence
embedding (skillcache.embed, 4070 Ti) plus a few cheap surface features; the
head is a small multinomial logistic regression in numpy (router.head).
router.train derives labels from Phase-0 decision-trace rows
(vault/traces/decisions.jsonl) by which tier ultimately succeeded.

Flag: JARVIS_ROUTER, default OFF. Nothing in the live turn loop imports this
package; `predict()` exists so the future hook site (brain/agent.py,
protected) has one call to make. With the flag off, predict() returns the
"standard" bucket with trained=False and touches no model.
"""
from __future__ import annotations

import os

BUCKETS: tuple[str, ...] = ("trivial", "standard", "long-horizon")
DEFAULT_BUCKET = "standard"
_TRUE = ("1", "on", "true", "yes")


def enabled() -> bool:
    """Master switch. Default OFF; not consulted by any live code path yet."""
    return os.getenv("JARVIS_ROUTER", "0").strip().lower() in _TRUE


def normalize_bucket(label: str) -> str:
    """Canonical BUCKETS spelling: 'long_horizon' / 'LONG-HORIZON' -> 'long-horizon'.
    Raises ValueError for anything that is not a bucket."""
    s = str(label or "").strip().lower().replace("_", "-")
    if s not in BUCKETS:
        raise ValueError(f"not a router bucket: {label!r}")
    return s


def predict(text: str) -> dict:
    """Bucket for `text`. Shape: {"bucket", "proba": {bucket: p}, "trained", "reason"}.
    Never raises. With the flag off (or no trained head) -> standard, untrained."""
    base = {"bucket": DEFAULT_BUCKET,
            "proba": {b: (1.0 if b == DEFAULT_BUCKET else 0.0) for b in BUCKETS},
            "trained": False, "reason": "router disabled (JARVIS_ROUTER=0)"}
    if not enabled():
        return base
    try:
        from . import features, head as _head
        h = _head.Head.load_default()
        if h is None or not h.trained:
            base["reason"] = "no trained head on disk"
            return base
        x = features.featurize(text)
        if x is None:
            base["reason"] = "no embedding available"
            return base
        proba = h.predict_proba(x.reshape(1, -1))[0]
        p = {b: float(round(v, 4)) for b, v in zip(h.labels, proba)}
        best = max(p, key=p.get)
        return {"bucket": best, "proba": p, "trained": True,
                "reason": f"head argmax {best} p={p[best]:.2f}"}
    except Exception as e:  # noqa: BLE001 — a router error must never break a turn
        base["reason"] = f"router error {type(e).__name__}"
        return base
