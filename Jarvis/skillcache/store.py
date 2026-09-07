"""SQLite persistence for the skill cache.

One row per verified command: the normalized utterance, its embedding (raw
float32 bytes — embed.py owns (de)serialization), the exact executed plan
(tool calls + args as JSON), and optional context (focused app/window).

Quarantine model (honesty invariant #3): `success_streak` is a SIGNED run —
positive = consecutive successes, negative = consecutive failures. A success
resets any failure run; a failure resets any success run. When the run reaches
-2 (two consecutive failed replays) the row is soft-deleted (`quarantined=1`),
kept for forensics but excluded from matching. This encodes "2 consecutive
failures -> quarantined" using only the columns in the spec'd schema.
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

# Jarvis/skillcache/store.py -> Jarvis/ -> Jarvis/vault/skillcache.db
_APP_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_DB = _APP_ROOT / "vault" / "skillcache.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS skills (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    utterance_norm TEXT    NOT NULL,
    embedding      BLOB,
    plan_json      TEXT    NOT NULL,
    context        TEXT,
    hits           INTEGER NOT NULL DEFAULT 0,
    success_streak INTEGER NOT NULL DEFAULT 1,
    quarantined    INTEGER NOT NULL DEFAULT 0,
    created        REAL    NOT NULL,
    last_used      REAL    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_skills_active ON skills (quarantined);
"""

# 2 consecutive failures -> quarantine.
_QUARANTINE_AT = -2


def db_path() -> Path:
    """Resolve the DB path: JARVIS_SKILLCACHE_DB env override, else vault default."""
    env = os.getenv("JARVIS_SKILLCACHE_DB", "").strip()
    return Path(env) if env else _DEFAULT_DB


def connect(path: str | os.PathLike | None = None) -> sqlite3.Connection:
    """Open (creating parent dir + schema) a connection with Row rows."""
    p = Path(path) if path is not None else db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


def _now() -> float:
    return time.time()


def add(conn: sqlite3.Connection, *, utterance_norm: str, embedding: bytes | None,
        plan_json: str, context: str | None = None) -> int:
    """Insert a freshly verified command. Returns the new row id.

    A recorded entry represents a known-good execution, so it starts at
    success_streak=1, hits=0, quarantined=0.
    """
    now = _now()
    cur = conn.execute(
        "INSERT INTO skills (utterance_norm, embedding, plan_json, context, "
        "hits, success_streak, quarantined, created, last_used) "
        "VALUES (?, ?, ?, ?, 0, 1, 0, ?, ?)",
        (utterance_norm, embedding, plan_json, context, now, now),
    )
    conn.commit()
    return int(cur.lastrowid)


def active_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """All non-quarantined rows (the match candidates)."""
    return list(conn.execute(
        "SELECT * FROM skills WHERE quarantined = 0 ORDER BY id"))


def all_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Every row incl. quarantined (forensics / tests)."""
    return list(conn.execute("SELECT * FROM skills ORDER BY id"))


def get(conn: sqlite3.Connection, entry_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM skills WHERE id = ?", (entry_id,)).fetchone()


def bump_hit(conn: sqlite3.Connection, entry_id: int) -> None:
    """Record that this cached plan was retrieved/replayed."""
    conn.execute(
        "UPDATE skills SET hits = hits + 1, last_used = ? WHERE id = ?",
        (_now(), entry_id))
    conn.commit()


def set_embedding(conn: sqlite3.Connection, entry_id: int, embedding: bytes) -> None:
    """Backfill a cached embedding (embed.py caches computed vectors in-db)."""
    conn.execute("UPDATE skills SET embedding = ? WHERE id = ?", (embedding, entry_id))
    conn.commit()


def report(conn: sqlite3.Connection, entry_id: int, ok: bool) -> sqlite3.Row | None:
    """Apply a replay outcome to success_streak; quarantine on 2 consecutive fails.

    Returns the updated row (or None if the id is unknown).
    """
    row = get(conn, entry_id)
    if row is None:
        return None
    streak = int(row["success_streak"])
    if ok:
        # success resets any failure run, then extends the success run
        streak = (streak if streak > 0 else 0) + 1
        quarantined = int(row["quarantined"])  # a success never un-quarantines here
    else:
        # failure resets any success run, then extends the failure run
        streak = (streak if streak < 0 else 0) - 1
        quarantined = 1 if streak <= _QUARANTINE_AT else int(row["quarantined"])
    conn.execute(
        "UPDATE skills SET success_streak = ?, quarantined = ?, last_used = ? "
        "WHERE id = ?",
        (streak, quarantined, _now(), entry_id))
    conn.commit()
    return get(conn, entry_id)
