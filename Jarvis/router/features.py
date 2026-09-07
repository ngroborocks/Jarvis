"""Feature extractor for the router: skill-cache embedding + cheap surface features.

Reuses skillcache.embed (sentence-transformers/all-MiniLM-L6-v2 on the 4070 Ti)
as the semantic feature. When that stack is not installed, falls back to the
Ollama `nomic-embed-text` embedding (JARVIS_ROUTER_EMBED_FALLBACK=ollama, the
default) so the scaffold is testable on this machine today; set the env to
"none" to disable the fallback. Returns None when no embedding is available —
callers treat that as "router unavailable", never as a crash.

Cheap features (appended, always available): word count / 20, character count
/ 200, number of coordinating tokens (then / and / after / next / once / , ),
and whether the text opens with a question word. These are the signals a
step-count-free "how much is being asked" classifier can use without the
model.
"""
from __future__ import annotations

import json
import os
import re

import numpy as np

_CONJ_RE = re.compile(r"\b(then|and then|after that|next|once|afterwards|also|and)\b|,", re.I)
_QUESTION_RE = re.compile(r"^\s*(what|who|when|where|why|how|is|are|do|does|can|could|will|would)\b", re.I)


def cheap_features(text: str) -> np.ndarray:
    t = text or ""
    words = t.split()
    return np.array([min(len(words), 40) / 20.0,
                     min(len(t), 400) / 200.0,
                     min(len(_CONJ_RE.findall(t)), 8) / 4.0,
                     1.0 if _QUESTION_RE.match(t) else 0.0], dtype=np.float32)


def _embed_skillcache(text: str):
    try:
        from skillcache import embed as _e             # type: ignore
        if _e.available():
            v = _e.embed(text)
            return None if v is None else np.asarray(v, dtype=np.float32)
    except Exception:
        return None
    return None


def _embed_ollama(text: str):
    if os.getenv("JARVIS_ROUTER_EMBED_FALLBACK", "ollama").strip().lower() != "ollama":
        return None
    try:
        import urllib.request
        req = urllib.request.Request(
            os.getenv("OLLAMA_HOST_URL", "http://localhost:11434") + "/api/embeddings",
            data=json.dumps({"model": os.getenv("JARVIS_EMBED_MODEL", "nomic-embed-text"),
                             "prompt": text}).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            vec = json.load(r).get("embedding")
        return None if not vec else np.asarray(vec, dtype=np.float32)
    except Exception:
        return None


def embed(text: str):
    """Semantic vector or None. Order: skillcache embedding, then Ollama fallback."""
    v = _embed_skillcache(text)
    if v is None:
        v = _embed_ollama(text)
    return v


def featurize(text: str, embedder=None):
    """Full feature vector (embedding ++ cheap features) or None if no embedding.
    `embedder` is injectable for tests."""
    v = (embedder or embed)(text)
    if v is None:
        return None
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    n = float(np.linalg.norm(v)) or 1.0
    return np.concatenate([v / n, cheap_features(text)])
