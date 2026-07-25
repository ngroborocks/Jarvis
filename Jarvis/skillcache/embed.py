"""Sentence-embedding layer for the skill cache.

A small sentence-transformers model turns utterances into unit vectors so
match.py can cosine-compare them. The model runs on the 4070 Ti (`cuda:1`, where
Torch lives on this box) with a CPU fallback. Vectors are float32; store.py
persists them as raw bytes in the `embedding` BLOB column and we cache them there
so an utterance is embedded at most once.

Lazy + fail-soft: sentence-transformers/torch are imported only when an embedding
is actually needed, and `available()` lets callers (and the hot path) degrade
gracefully when the model or its deps are absent — matching the project's
optional-integration convention.
"""
from __future__ import annotations

import os
import numpy as np

_DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
_model = None            # cached SentenceTransformer
_load_error: str | None = None


def _pick_device() -> str:
    """cuda:1 (the 4070 Ti) when present, else cuda:0, else cpu. Env-overridable."""
    override = os.getenv("JARVIS_SKILLCACHE_DEVICE", "").strip()
    if override:
        return override
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda:1" if torch.cuda.device_count() >= 2 else "cuda:0"
    except Exception:  # noqa: BLE001 — torch missing/broken -> cpu
        pass
    return "cpu"


def _get_model():
    """Load (once) the embedding model, or record why it can't load."""
    global _model, _load_error
    if _model is not None or _load_error is not None:
        return _model
    try:
        from sentence_transformers import SentenceTransformer
        name = os.getenv("JARVIS_SKILLCACHE_MODEL", _DEFAULT_MODEL)
        _model = SentenceTransformer(name, device=_pick_device())
    except Exception as e:  # noqa: BLE001
        _load_error = f"{type(e).__name__}: {e}"
        _model = None
    return _model


def available() -> bool:
    """True if the embedding model can be used (deps present + model loads)."""
    return _get_model() is not None


def dim() -> int | None:
    m = _get_model()
    return int(m.get_sentence_embedding_dimension()) if m is not None else None


def embed(text: str) -> np.ndarray | None:
    """Embed `text` to a float32 UNIT vector (cosine == dot), or None if unavailable."""
    m = _get_model()
    if m is None:
        return None
    vec = m.encode([text], normalize_embeddings=True, convert_to_numpy=True)[0]
    return np.asarray(vec, dtype=np.float32)


def to_blob(vec: np.ndarray) -> bytes:
    """float32 vector -> raw bytes for the BLOB column."""
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_blob(blob: bytes | None) -> np.ndarray | None:
    """Raw BLOB bytes -> float32 vector (None/empty -> None)."""
    if not blob:
        return None
    return np.frombuffer(blob, dtype=np.float32)


def get_or_compute(conn, entry_id: int, text: str) -> np.ndarray | None:
    """Return a row's cached embedding, computing + persisting it on first need."""
    from . import store
    row = store.get(conn, entry_id)
    if row is not None:
        cached = from_blob(row["embedding"])
        if cached is not None:
            return cached
    vec = embed(text)
    if vec is not None and row is not None:
        store.set_embedding(conn, entry_id, to_blob(vec))
    return vec
