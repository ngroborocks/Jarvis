"""
Tool-gap logging + teach-mode trigger tests (v6, 2026-09-07). Fully offline:
the gap log is pointed at a temp file, embeddings are disabled so the difflib
fallback runs, and skill-research's attempt() is injected. Run:
    python -m tests.test_skillresearch_toolgap_teach
"""

import importlib
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_TMP = Path(tempfile.mkdtemp(prefix="toolgap_"))
os.environ["JARVIS_TOOLGAP_LOG"] = str(_TMP / "tool_gaps.jsonl")
os.environ["JARVIS_TOOLGAP_EMBED"] = "0"          # difflib fallback, no network
os.environ.pop("JARVIS_TEACH_MODE", None)

from skillresearch import toolgap, teach  # noqa: E402


def test_normalize_strips_wake_and_punctuation():
    assert toolgap.normalize("Hey Jarvis, Convert THIS to PDF!") == "convert this to pdf"
    assert toolgap.normalize("") == ""
    print("ok  normalize: wake prefix + punctuation stripped, lower-cased")


def test_nearest_uses_difflib_when_embeddings_off():
    corpus = [("notes/add", "add a note"), ("media/music", "play music"),
              ("files/search", "search files")]
    near, method = toolgap.nearest_skills("play some music please", k=2, corpus=corpus)
    assert method == "difflib"
    assert len(near) == 2 and near[0]["name"] == "media/music"
    assert 0.0 <= near[0]["distance"] <= near[1]["distance"] <= 1.0
    print("ok  nearest_skills: difflib fallback, sorted by distance")


def test_log_gap_writes_one_record_and_never_raises():
    rec = toolgap.log_gap("convert this doc to pdf", reason="no_valid_plan",
                          ctx={"source": "research"},
                          nearest=[{"name": "files/open", "distance": 0.4}])
    assert rec and rec["kind"] == "tool_gap" and rec["reason"] == "no_valid_plan"
    rows = toolgap.read_gaps()
    assert len(rows) == 1 and rows[0]["normalized"] == "convert this doc to pdf"
    assert rows[0]["nearest"][0]["name"] == "files/open" and rows[0]["method"] == "given"
    # A second call appends, never truncates.
    toolgap.log_gap("rip a dvd", reason="no_valid_plan", nearest=[])
    assert len(toolgap.read_gaps()) == 2
    print("ok  log_gap: appends one JSONL record per gap (log only)")


def test_log_gap_is_log_only_no_side_effects():
    src = Path(toolgap.__file__).read_text(encoding="utf-8")
    for forbidden in ("exec(", "eval(", "subprocess", "__import__", "shutil", "os.remove"):
        assert forbidden not in src, f"toolgap must not {forbidden!r}"
    print("ok  toolgap: no codegen / no auto-creation paths in the module")


def test_teach_flag_off_is_inert():
    os.environ.pop("JARVIS_TEACH_MODE", None)
    assert teach.enabled() is False
    assert teach.parse("learn how to convert a docx to pdf") is None
    assert teach.handle("learn how to convert a docx to pdf",
                        attempt=lambda *a, **k: {"ask": "?"}) is None
    print("ok  teach: JARVIS_TEACH_MODE off -> parse/handle return None")


def test_teach_parse_and_handle_flag_on():
    os.environ["JARVIS_TEACH_MODE"] = "1"
    try:
        assert teach.parse("Hey Jarvis, learn how to convert a docx to pdf") == \
            "convert a docx to pdf"
        assert teach.parse("teach yourself how to rip a DVD.") == "rip a DVD"
        assert teach.parse("open spotify") is None            # not a teach request
        assert teach.parse("learn how to x") is None           # goal too short
        seen = {}

        def fake_attempt(goal, ctx=None, force=False):
            seen.update(goal=goal, ctx=ctx, force=force)
            return {"ask": f"plan for {goal}?"}

        out = teach.handle("learn how to convert a docx to pdf", attempt=fake_attempt)
        assert out == {"ask": "plan for convert a docx to pdf?"}
        assert seen["force"] is True and seen["ctx"]["source"] == "teach"
        # attempt() failures never propagate
        assert teach.handle("learn how to do something odd",
                            attempt=lambda *a, **k: 1 / 0) is None
    finally:
        os.environ.pop("JARVIS_TEACH_MODE", None)
    print("ok  teach: flag on -> goal parsed, attempt(force=True, ctx.source=teach)")


def test_hook_attempt_accepts_force_and_stays_inert_when_disabled():
    os.environ.pop("JARVIS_SKILLRESEARCH", None)
    from skillresearch import hook
    importlib.reload(hook)
    assert hook.attempt("learn how to rip a dvd", force=True) is None
    print("ok  hook.attempt(force=True) exists and is inert with the flag off")


_TESTS = [
    test_normalize_strips_wake_and_punctuation,
    test_nearest_uses_difflib_when_embeddings_off,
    test_log_gap_writes_one_record_and_never_raises,
    test_log_gap_is_log_only_no_side_effects,
    test_teach_flag_off_is_inert,
    test_teach_parse_and_handle_flag_on,
    test_hook_attempt_accepts_force_and_stays_inert_when_disabled,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} TOOLGAP/TEACH TESTS PASSED")
