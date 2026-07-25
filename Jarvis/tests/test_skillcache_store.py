"""skillcache.store — schema, insert, hit-bump, streak + quarantine.

Run: python -m tests.test_skillcache_store   (from the Jarvis/ dir)
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from skillcache import store


def _fresh_db():
    d = tempfile.mkdtemp(prefix="sc_store_")
    return str(Path(d) / "skillcache.db")


def test_add_and_active_rows():
    conn = store.connect(_fresh_db())
    eid = store.add(conn, utterance_norm="open obs", embedding=b"\x00\x01",
                    plan_json='[{"name":"app_open","args":{"name":"OBS"}}]',
                    context=None)
    assert eid == 1
    rows = store.active_rows(conn)
    assert len(rows) == 1
    r = rows[0]
    assert r["utterance_norm"] == "open obs"
    assert r["success_streak"] == 1 and r["hits"] == 0 and r["quarantined"] == 0
    print("ok add_and_active_rows")


def test_bump_hit():
    conn = store.connect(_fresh_db())
    eid = store.add(conn, utterance_norm="x", embedding=None, plan_json="[]")
    store.bump_hit(conn, eid)
    store.bump_hit(conn, eid)
    assert store.get(conn, eid)["hits"] == 2
    print("ok bump_hit")


def test_quarantine_after_two_consecutive_failures():
    conn = store.connect(_fresh_db())
    eid = store.add(conn, utterance_norm="x", embedding=None, plan_json="[]")
    r = store.report(conn, eid, ok=False)          # 1st failure
    assert r["success_streak"] == -1 and r["quarantined"] == 0
    r = store.report(conn, eid, ok=False)          # 2nd consecutive -> quarantine
    assert r["success_streak"] == -2 and r["quarantined"] == 1
    # quarantined rows drop out of the match candidate set
    assert all(row["id"] != eid for row in store.active_rows(conn))
    assert any(row["id"] == eid for row in store.all_rows(conn))   # kept for forensics
    print("ok quarantine_after_two_consecutive_failures")


def test_success_resets_failure_run():
    conn = store.connect(_fresh_db())
    eid = store.add(conn, utterance_norm="x", embedding=None, plan_json="[]")
    store.report(conn, eid, ok=False)              # streak -1
    r = store.report(conn, eid, ok=True)           # reset + increment -> 1
    assert r["success_streak"] == 1 and r["quarantined"] == 0
    # a single later failure must NOT quarantine (run was reset)
    r = store.report(conn, eid, ok=False)
    assert r["success_streak"] == -1 and r["quarantined"] == 0
    print("ok success_resets_failure_run")


def test_report_unknown_id():
    conn = store.connect(_fresh_db())
    assert store.report(conn, 999, ok=True) is None
    print("ok report_unknown_id")


_TESTS = [test_add_and_active_rows, test_bump_hit,
          test_quarantine_after_two_consecutive_failures,
          test_success_resets_failure_run, test_report_unknown_id]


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
