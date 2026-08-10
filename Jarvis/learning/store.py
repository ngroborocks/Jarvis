"""
Topic vector store (Phase 6).

One folder per learned topic under memory/topics/<slug>/ (gitignored — can get
large), holding:
  chunks.jsonl   one JSON per line: {"text", "source", "vec"}
  meta.json      {"topic", "status", "progress_pct", "created", "updated",
                  "queue": [pending queries], "done_queries": [...]}

Embeddings come from Ollama's /api/embed using the local model — no new
dependency, fully local. If Ollama is unreachable we fall back to a cheap
hashing bag-of-words vector so learning/RAG still function (worse recall,
never a crash). Cosine similarity over numpy for retrieval.

DEPENDENCY-LIGHT on purpose: stdlib + numpy + the existing ollama client.
"""

import hashlib
import json
import math
import os
import re
import threading
import time

import numpy as np

from state import _CODE_DIR

TOPICS_DIR = os.path.join(_CODE_DIR, "memory", "topics")

_EMBED_MODEL = os.getenv("JARVIS_EMBED_MODEL", "llama3.1:8b")
_HASH_DIM = 512                      # fallback embedding dimensionality

_lock = threading.Lock()


def slugify(topic: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", topic.strip().lower()).strip("_")
    return s[:60] or "topic"


def topic_dir(topic: str) -> str:
    return os.path.join(TOPICS_DIR, slugify(topic))


def list_topics() -> list[str]:
    if not os.path.isdir(TOPICS_DIR):
        return []
    out = []
    for d in sorted(os.listdir(TOPICS_DIR)):
        meta = _load_meta_path(os.path.join(TOPICS_DIR, d, "meta.json"))
        if meta:
            out.append(meta.get("topic", d))
    return out


# --------------------------------------------------------------------------- #
# Embeddings                                                                    #
# --------------------------------------------------------------------------- #

def _hash_embed(text: str) -> list[float]:
    """Deterministic bag-of-words hashing vector — offline fallback only."""
    vec = np.zeros(_HASH_DIM, dtype=np.float32)
    for w in re.findall(r"[a-z0-9']+", text.lower()):
        h = int(hashlib.md5(w.encode()).hexdigest()[:8], 16)
        vec[h % _HASH_DIM] += 1.0
    n = float(np.linalg.norm(vec))
    return (vec / n).tolist() if n > 0 else vec.tolist()


def embed(text: str) -> tuple[list[float], str]:
    """Return (vector, kind) where kind is 'ollama' or 'hash' (fallback)."""
    try:
        import ollama
        resp = ollama.embed(model=_EMBED_MODEL, input=text[:2000])
        vec = resp["embeddings"][0]
        n = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / n for v in vec], "ollama"
    except Exception:
        return _hash_embed(text), "hash"


# --------------------------------------------------------------------------- #
# Meta / chunks I/O                                                             #
# --------------------------------------------------------------------------- #

def _load_meta_path(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def load_meta(topic: str) -> dict | None:
    return _load_meta_path(os.path.join(topic_dir(topic), "meta.json"))


def save_meta(topic: str, meta: dict) -> None:
    d = topic_dir(topic)
    os.makedirs(d, exist_ok=True)
    meta["updated"] = time.time()
    tmp = os.path.join(d, ".meta.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f)
    os.replace(tmp, os.path.join(d, "meta.json"))


def new_meta(topic: str, queue: list[str]) -> dict:
    meta = {"topic": topic, "status": "learning", "progress_pct": 0,
            "created": time.time(), "updated": time.time(),
            "queue": queue, "done_queries": [], "n_chunks": 0}
    save_meta(topic, meta)
    return meta


def add_chunk(topic: str, text: str, source: str) -> str:
    """Embed + append one knowledge chunk. Returns the embedding kind used."""
    text = text.strip()
    if not text:
        return "skipped"
    vec, kind = embed(text)
    line = json.dumps({"text": text[:4000], "source": source[:300], "vec": vec})
    d = topic_dir(topic)
    os.makedirs(d, exist_ok=True)
    with _lock:
        with open(os.path.join(d, "chunks.jsonl"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return kind


def load_chunks(topic: str) -> list[dict]:
    path = os.path.join(topic_dir(topic), "chunks.jsonl")
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        pass
    return out


# --------------------------------------------------------------------------- #
# Retrieval (RAG)                                                               #
# --------------------------------------------------------------------------- #

def retrieve(topic: str, query: str, k: int = 4) -> list[dict]:
    """Top-k chunks by cosine similarity to the query."""
    chunks = load_chunks(topic)
    if not chunks:
        return []
    qvec, qkind = embed(query)
    q = np.asarray(qvec, dtype=np.float32)
    scored = []
    for c in chunks:
        v = np.asarray(c.get("vec") or [], dtype=np.float32)
        if v.shape != q.shape:
            # mixed embedding kinds (ollama vs hash fallback) — re-embed cheaply
            v = np.asarray(_hash_embed(c["text"]), dtype=np.float32)
            if qkind != "hash":
                q2 = np.asarray(_hash_embed(query), dtype=np.float32)
                scored.append((float(np.dot(q2, v)), c))
                continue
        denom = (np.linalg.norm(q) * np.linalg.norm(v)) or 1.0
        scored.append((float(np.dot(q, v) / denom), c))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [c for _, c in scored[:k]]


def find_topic(text: str) -> str | None:
    """Return the known topic name mentioned in `text`, if any (longest match)."""
    t = text.lower()
    best = None
    for topic in list_topics():
        if topic.lower() in t and (best is None or len(topic) > len(best)):
            best = topic
    return best
