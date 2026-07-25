"""skillcache end-to-end through the public hook API with a FAKE dispatcher.

Proves the honesty invariants at the hook layer:
  #1 record() only stores verified successes; verify_success() gates it.
  #2 a hit yields a plan that we run through the (fake) dispatcher — the cache
     proposes, the dispatcher executes.
  #3 two failed replays quarantine the entry; it then stops matching.
  #4 every lookup/record/result emits a cache event.

The embedding model and the adaptation model are stubbed, so this is hermetic.

Run: python -m tests.test_skillcache_integration
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from skillcache import adapt, embed, hook, log, match, store

# --- stubs ---------------------------------------------------------------------
_VECS = {"open obs": np.asarray([1.0, 0.0, 0.0], dtype=np.float32),
         "close window": np.asarray([0.0, 1.0, 0.0], dtype=np.float32)}
_ORIG = {}
_EVENTS: list[dict] = []


def _stub_embed(text: str):
    return _VECS.get(match.normalize(text), np.asarray([0.0, 0.0, 1.0], dtype=np.float32))


def _stub_adapt(cached_plan, utterance, **kw):
    # "adapt" = keep names, echo args (a real model would tweak values)
    return [{"name": c["name"], "args": dict(c.get("args") or {})} for c in cached_plan]


def _setup():
    d = tempfile.mkdtemp(prefix="sc_int_")
    os.environ["JARVIS_SKILLCACHE"] = "1"
    os.environ["JARVIS_SKILLCACHE_DB"] = str(Path(d) / "sc.db")
    _ORIG["embed"] = embed.embed
    _ORIG["adapt"] = adapt.adapt
    _ORIG["log"] = log.event
    embed.embed = _stub_embed
    adapt.adapt = _stub_adapt
    _EVENTS.clear()
    log.event = lambda kind, **kw: _EVENTS.append({"kind": kind, **kw})


def _teardown():
    embed.embed = _ORIG["embed"]
    adapt.adapt = _ORIG["adapt"]
    log.event = _ORIG["log"]
    os.environ.pop("JARVIS_SKILLCACHE", None)
    os.environ.pop("JARVIS_SKILLCACHE_DB", None)


class FakeDispatcher:
    """Stands in for the normal _execute path; records what it ran."""
    def __init__(self, outcome="OBS opened, sir."):
        self.calls = []
        self.outcome = outcome

    def run(self, calls):
        actions = []
        for c in calls:
            fn = c["function"]
            self.calls.append((fn["name"], fn["arguments"]))
            actions.append(self.outcome)
        return actions


_FRESH_PLAN = [{"function": {"name": "app_open", "arguments": {"name": "OBS"}}}]


def test_miss_then_record_then_hit_replays_and_reports():
    _setup()
    try:
        disp = FakeDispatcher()
        # 1) MISS on an empty cache -> normal path (None)
        assert hook.lookup("open obs") is None
        assert _EVENTS[-1]["kind"] == "cache_miss"

        # 2) fresh turn verified success -> record
        assert hook.verify_success(["OBS opened, sir."]) is True
        eid = hook.record("open obs", _FRESH_PLAN, verified=True)
        assert eid is not None
        assert store.get(store.connect(), eid)["success_streak"] == 1

        # 3) repeat command -> HIT -> adapted plan runs through the dispatcher (#2)
        hit = hook.lookup("open obs")
        assert hit is not None and hit["entry_id"] == eid
        assert any(e["kind"] == "cache_hit" for e in _EVENTS)
        disp.run(hit["calls"])
        assert disp.calls == [("app_open", {"name": "OBS"})]

        # 4) report the good replay -> streak grows
        hook.report_result(eid, True)
        assert store.get(store.connect(), eid)["success_streak"] == 2
        assert _EVENTS[-1]["kind"] == "cache_result"
        print("ok miss_then_record_then_hit_replays_and_reports")
    finally:
        _teardown()


def test_never_records_a_non_success():
    _setup()
    try:
        # verify_success is False -> agent would NOT call record; assert the gate
        assert hook.verify_success(["(failed: boom)"]) is False
        assert hook.verify_success([]) is False
        assert hook.verify_success(["I didn't actually do that, sir."]) is False
        # record() with verified=False is a hard no-op (#1)
        assert hook.record("open obs", _FRESH_PLAN, verified=False) is None
        assert store.active_rows(store.connect()) == []
        print("ok never_records_a_non_success")
    finally:
        _teardown()


def test_two_failed_replays_quarantine_then_stop_matching():
    _setup()
    try:
        eid = hook.record("open obs", _FRESH_PLAN, verified=True)
        assert hook.lookup("open obs") is not None            # matches while healthy
        hook.report_result(eid, False)                        # 1st fail
        assert store.get(store.connect(), eid)["quarantined"] == 0
        hook.report_result(eid, False)                        # 2nd consecutive fail
        assert store.get(store.connect(), eid)["quarantined"] == 1   # (#3)
        assert hook.lookup("open obs") is None                # quarantined -> no match
        print("ok two_failed_replays_quarantine_then_stop_matching")
    finally:
        _teardown()


def test_dissimilar_utterance_misses():
    _setup()
    try:
        hook.record("open obs", _FRESH_PLAN, verified=True)
        assert hook.lookup("close window") is None            # orthogonal vector
        print("ok dissimilar_utterance_misses")
    finally:
        _teardown()


_TESTS = [test_miss_then_record_then_hit_replays_and_reports,
          test_never_records_a_non_success,
          test_two_failed_replays_quarantine_then_stop_matching,
          test_dissimilar_utterance_misses]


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
