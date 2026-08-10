"""
Miss-flagging tests (Task 4). Offline; vault at a temp dir. Confirms: the main
log stays append-only, "that was wrong" marks the MOST RECENT entry incorrect via
an appended correction, the trigger-phrase matcher works, and the flag tool is
local/ungated/in the safe set and cannot reach a gated action. Run:
    python -m tests.test_dispatch_missflag
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap
from dispatch import log as dlog, safe_tools, router


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_flag_")))


def test_flag_last_marks_most_recent_incorrect():
    _temp_vault()
    dlog.dispatch_log_append(dlog.make_record("first request", "chat"))
    dlog.dispatch_log_append(dlog.make_record("second request", "app_open"))
    out = dlog.flag_last(reason="should have searched")
    assert "flagged" in out.lower()
    recs = dlog.read_records()                     # labels applied by default
    assert recs[-1]["raw_request"] == "second request"
    assert recs[-1]["outcome_placeholder"] == dlog.OUTCOME_INCORRECT
    # The earlier record is untouched.
    assert recs[0]["outcome_placeholder"] == dlog.OUTCOME_UNLABELLED
    print("ok  flag_last marks the most recent entry incorrect (earlier untouched)")


def test_main_log_stays_append_only():
    _temp_vault()
    dlog.dispatch_log_append(dlog.make_record("r1", "chat"))
    dlog.dispatch_log_append(dlog.make_record("r2", "chat"))
    shard = sorted((vault.VAULT_DIR / "dispatch_log").glob("[0-9]*.jsonl"))[0]
    text_before = shard.read_text(encoding="utf-8")
    dlog.flag_last()
    # The correction lands in a SEPARATE file; the main shard is byte-identical.
    assert shard.read_text(encoding="utf-8") == text_before, "main log was mutated!"
    assert dlog.corrections_file().exists()
    # Raw read (no labels) shows the original outcome, proving no rewrite.
    assert dlog.read_records(apply_labels=False)[-1]["outcome_placeholder"] \
        == dlog.OUTCOME_UNLABELLED
    print("ok  main dispatch log is never rewritten; correction is a side-file")


def test_flag_with_nothing_logged():
    _temp_vault()
    assert "no recent decision" in dlog.flag_last()
    print("ok  flag_last with empty log -> explicit spoken line, no crash")


def test_trigger_phrase_matcher():
    for yes in ("that was wrong", "Jarvis, that's wrong", "you got that wrong",
                "hey jarvis that was incorrect", "mark that wrong"):
        assert dlog.is_miss_flag(yes), yes
    for no in ("open OBS", "what's the weather", "that was great", "thanks"):
        assert not dlog.is_miss_flag(no), no
    print("ok  'that was wrong' trigger matcher (and non-triggers)")


def test_end_to_end_route_then_flag():
    _temp_vault()
    bootstrap.register_all()
    router.route("open OBS", chat_fn=lambda m, t, think=False: None)
    # The user immediately says "that was wrong".
    assert dlog.is_miss_flag("that was wrong")
    dlog.flag_last(reason="OBS was already open")
    rec = dlog.read_records()[-1]
    assert rec["chosen_skill"] == "app_open"
    assert rec["outcome_placeholder"] == dlog.OUTCOME_INCORRECT
    print("ok  end-to-end: route a request, then flag it wrong in the moment")


def test_flag_tool_local_ungated_in_safe_set():
    bootstrap.register_all()
    import dispatch.log  # noqa: F401  (registers the tool)
    t = registry.get("dispatch_log_flag_last")
    assert t is not None and t.gated is False
    assert "dispatch_log_flag_last" in safe_tools.SAFE_TOOLS
    assert safe_tools.verify_no_gated() == []
    # Runs without allow_gated (proves ungated) and never calls another tool.
    _temp_vault()
    dlog.dispatch_log_append(dlog.make_record("x", "chat"))
    assert "flagged" in registry.run("dispatch_log_flag_last").lower()
    import inspect
    src = inspect.getsource(dlog.flag_last)
    assert "registry.run" not in src, "miss-flag must never invoke another tool"
    # Not offered to the model.
    assert "dispatch_log_flag_last" not in {s["function"]["name"]
                                            for s in router._schemas()}
    print("ok  miss-flag is local, ungated, in the safe set, never reaches a gated action")


_TESTS = [
    test_flag_last_marks_most_recent_incorrect,
    test_main_log_stays_append_only,
    test_flag_with_nothing_logged,
    test_trigger_phrase_matcher,
    test_end_to_end_route_then_flag,
    test_flag_tool_local_ungated_in_safe_set,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} MISS-FLAG TESTS PASSED")
