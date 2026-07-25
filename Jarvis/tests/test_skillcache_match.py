"""skillcache.match — normalize + cosine decision bands (hit/ask/miss).

Embeddings are injected (the sentence-transformers model is not required here),
so the thresholds are exercised deterministically.

Run: python -m tests.test_skillcache_match
"""
from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from skillcache import embed, match, store

_ORIG_EMBED = embed.embed


def _fresh_db():
    d = tempfile.mkdtemp(prefix="sc_match_")
    return str(Path(d) / "skillcache.db")


def _unit(vec):
    v = np.asarray(vec, dtype=np.float32)
    return v / np.linalg.norm(v)


def _vec_at_cosine(c: float):
    """A unit vector whose cosine with [1,0] is exactly c."""
    return _unit([c, math.sqrt(max(0.0, 1.0 - c * c))])


def _seed_one(conn):
    return store.add(conn, utterance_norm="open obs",
                     embedding=embed.to_blob(_unit([1.0, 0.0])),
                     plan_json='[{"name":"app_open","args":{"name":"OBS"}}]')


def test_normalize():
    assert match.normalize("  Open   OBS! ") == "open obs"
    assert match.normalize("Close the Window.") == "close the window"
    print("ok normalize")


def test_hit_band():
    conn = store.connect(_fresh_db())
    eid = _seed_one(conn)
    embed.embed = lambda t: _unit([1.0, 0.0])          # cosine 1.0
    try:
        r = match.match(conn, "open obs")
        assert r.decision == match.HIT and r.entry_id == eid
        assert r.score >= match.HIT_THRESHOLD
    finally:
        embed.embed = _ORIG_EMBED
    print("ok hit_band")


def test_ask_band():
    conn = store.connect(_fresh_db())
    _seed_one(conn)
    embed.embed = lambda t: _vec_at_cosine(0.85)       # 0.80 <= c < 0.92
    try:
        r = match.match(conn, "launch obs please")
        assert r.decision == match.ASK, r.score
        assert match.ASK_THRESHOLD <= r.score < match.HIT_THRESHOLD
    finally:
        embed.embed = _ORIG_EMBED
    print("ok ask_band")


def test_miss_band():
    conn = store.connect(_fresh_db())
    _seed_one(conn)
    embed.embed = lambda t: _vec_at_cosine(0.5)        # < 0.80
    try:
        r = match.match(conn, "what time is it")
        assert r.decision == match.MISS
    finally:
        embed.embed = _ORIG_EMBED
    print("ok miss_band")


def test_quarantined_excluded():
    conn = store.connect(_fresh_db())
    eid = _seed_one(conn)
    store.report(conn, eid, ok=False)
    store.report(conn, eid, ok=False)                  # quarantined
    embed.embed = lambda t: _unit([1.0, 0.0])          # would be a perfect hit
    try:
        r = match.match(conn, "open obs")
        assert r.decision == match.MISS, "quarantined row must not match"
    finally:
        embed.embed = _ORIG_EMBED
    print("ok quarantined_excluded")


def test_unavailable_embedder_is_miss():
    conn = store.connect(_fresh_db())
    _seed_one(conn)
    embed.embed = lambda t: None                       # model unavailable
    try:
        r = match.match(conn, "open obs")
        assert r.decision == match.MISS
    finally:
        embed.embed = _ORIG_EMBED
    print("ok unavailable_embedder_is_miss")


_TESTS = [test_normalize, test_hit_band, test_ask_band, test_miss_band,
          test_quarantined_excluded, test_unavailable_embedder_is_miss]


if __name__ == "__main__":
    fails = 0
    for t in _TESTS:
        try:
            t()
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"FAIL {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(_TESTS) - fails}/{len(_TESTS)} passed")
    sys.exit(1 if fails else 0)
