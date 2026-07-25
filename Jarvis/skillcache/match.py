"""Retrieval: normalize an utterance and cosine-match it against cached skills.

Decision bands (spec):
  cosine >= 0.92          -> HIT   (adapt + replay the cached plan)
  0.80 <= cosine < 0.92   -> ASK   (confirm once: "same steps?")
  cosine < 0.80           -> MISS  (normal reasoning path)

Only non-quarantined rows are candidates. Rows missing a cached embedding get one
computed + persisted on demand (embed.get_or_compute).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from . import embed, store

HIT_THRESHOLD = 0.92
ASK_THRESHOLD = 0.80

HIT = "hit"
ASK = "ask"
MISS = "miss"


@dataclass
class MatchResult:
    decision: str            # HIT | ASK | MISS
    entry_id: int | None = None
    score: float = 0.0
    utterance_norm: str = ""
    row: object = None       # sqlite3.Row of the best candidate (None on miss)


def normalize(utterance: str) -> str:
    """Deterministic lowercase / whitespace-collapsed / trailing-punct-stripped form."""
    s = (utterance or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    s = s.strip(" \t\r\n.,!?;:")
    return s


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def _band(score: float) -> str:
    if score >= HIT_THRESHOLD:
        return HIT
    if score >= ASK_THRESHOLD:
        return ASK
    return MISS


def match(conn, utterance: str) -> MatchResult:
    """Best decision for `utterance` over the active cache. Never raises on an
    unavailable embedder — it returns MISS so the normal path takes over."""
    norm = normalize(utterance)
    qvec = embed.embed(norm)
    if qvec is None:
        return MatchResult(decision=MISS, utterance_norm=norm)

    best_id: int | None = None
    best_score = 0.0
    best_row = None
    for row in store.active_rows(conn):
        rvec = embed.from_blob(row["embedding"])
        if rvec is None:
            rvec = embed.get_or_compute(conn, int(row["id"]), row["utterance_norm"])
        if rvec is None:
            continue
        score = _cosine(qvec, rvec)
        if score > best_score:
            best_score, best_id, best_row = score, int(row["id"]), row

    return MatchResult(decision=_band(best_score), entry_id=best_id,
                       score=best_score, utterance_norm=norm, row=best_row)
