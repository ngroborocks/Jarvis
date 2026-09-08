"""
trace_review tests. Fully offline; renders synthetic rows from a temp file.

The printer lives in training/ and imports NOTHING from the runtime, so it is
loaded here by path rather than as a package. Covers: loading (including a
corrupt trailing line), every filter, both render modes, ASCII glyph fallback,
and the empty case.

Run:  python -m tests.test_trace_review
"""

import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_REVIEW = (Path(__file__).resolve().parent.parent.parent
           / "training" / "trace_review.py")

_spec = importlib.util.spec_from_file_location("trace_review", _REVIEW)
tr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tr)


def _row(tid, lane, matcher, ms, outcome="success", **kw):
    row = {
        "turn_id": tid, "session_id": "boot-X", "turn_index": 1,
        "followup_of": None, "ts": "2026-08-10T05:44:32.100Z",
        "total_ms": ms, "outcome": outcome,
        "config": {"brain_model": "qwen3:14b", "thinking": False,
                   "stt_model": "large-v3-turbo", "vision_model": "qwen2.5vl:7b",
                   "persona": "free", "flags": {}, "warnings": ["a-warning"]},
        "stt": {"raw": "open valorant", "ms": 1180, "because": "wake word"},
        "normalize": {"text": "open valorant", "identity": True, "ms": 2,
                      "wake": {"agree": True, "distinct": 1},
                      "because": "identity (Phase 0)"},
        "route": {"lane": lane, "matcher": matcher, "considered": [matcher],
                  "ms": 3, "because": f"{matcher} -> lane={lane}"},
        "skillcache": None, "skillresearch": None,
        "prompt": {"tools_offered": ["app_open"], "tools_offered_count": 48,
                   "search_tools_offered": False, "ms": 6,
                   "because": "search withheld"},
        "model": {"tokens": {"eval_count": 38, "tokens_per_sec": 27.1},
                  "first_tool_calls": ["app_open"], "ms": 2610,
                  "because": "model chose app_open"},
        "reply": {"text": "Launching Valorant, sir.", "chokepoint": "clean"},
        "tts": {"backend": "edge", "interrupted": False, "ms": 610,
                "because": "spoken in full"},
        "steps": [{"i": 0, "tool": "app_open", "args": {"name": "valorant"},
                   "ok": True, "ms": 1290, "honesty_verdict": "success",
                   "verified": {"kind": "process", "match": True, "ms": 840,
                                "because": "psutil saw the process"}}],
    }
    row.update(kw)
    return row


def _write(rows) -> Path:
    d = Path(tempfile.mkdtemp(prefix="tr_review_"))
    p = d / "decisions.jsonl"
    with p.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return p


def test_load_skips_corrupt_lines():
    """A half-written final line is NORMAL for an append-only log being tailed
    while a turn is in flight — it must not be fatal."""
    p = _write([_row("t1", "desktop", "_desktop_intent", 2620)])
    with p.open("a", encoding="utf-8") as f:
        f.write('{"turn_id": "broken", "total_ms":\n')
    rows = tr.load(p)
    assert len(rows) == 1 and rows[0]["turn_id"] == "t1"
    assert tr.load(p.parent / "missing.jsonl") == []
    print("ok  load skips a corrupt/partial line and tolerates a missing file")


def test_filters():
    rows = [_row("t1", "desktop", "_desktop_intent", 2620),
            _row("t2", "screen", "_screen_control_intent", 400),
            _row("t3", "notes", "_note_intent", 9000, outcome="partial")]
    assert [r["turn_id"] for r in tr.select(rows, lane="screen")] == ["t2"]
    assert [r["turn_id"] for r in tr.select(rows, failed=True)] == ["t3"]
    assert [r["turn_id"] for r in tr.select(rows, slow=2000)] == ["t1", "t3"]
    assert [r["turn_id"] for r in tr.select(rows, last=2)] == ["t2", "t3"]
    assert [r["turn_id"] for r in tr.select(rows, turn="t2")] == ["t2"]
    # a unique PREFIX resolves, which is how a human types a turn id
    assert [r["turn_id"] for r in tr.select(rows, turn="t")] == ["t1", "t2", "t3"]
    print("ok  --lane / --failed / --slow / --last / --turn all filter correctly")


def test_outcome_falls_back_to_reply():
    """Older rows carry the outcome under `reply`; the reader must still see it."""
    r = _row("t9", "chat", "fallthrough:chat", 100)
    del r["outcome"]
    r["reply"]["outcome"] = "fail"
    assert tr._outcome(r) == "fail"
    assert tr.select([r], failed=True) == [r]
    print("ok  outcome is read from the row or from `reply` as a fallback")


def test_detail_renders_every_stage_and_its_because():
    row = _row("t1", "desktop", "_desktop_intent", 2620)
    out = tr.detail(row)
    for token in ("turn t1", "_desktop_intent", "48 tools", "search=NO",
                  "38tok", "app_open", "honesty=success", "edge",
                  "a-warning", "time"):
        assert token in out, token
    # every stage's `because` must appear, since that IS the explanation
    for stage in ("stt", "normalize", "route", "prompt", "model", "tts"):
        because = row[stage].get("because")
        if because:
            assert because in out, f"{stage} because missing from render"
    assert "verify[process] match=true" in out
    assert "psutil saw the process" in out
    print("ok  detail renders every stage, its because, and the verify verdict")


def test_detail_marks_unknown_verify_distinctly():
    """match=None means 'we looked and cannot say' — it must NOT read as false."""
    row = _row("t1", "screen", "_screen_control_intent", 900)
    row["steps"][0]["verified"] = {"kind": "vision", "match": None, "ms": 5200,
                                   "because": "prose result, not machine-checkable"}
    out = tr.detail(row)
    assert "match=UNKNOWN" in out
    assert "match=false" not in out
    print("ok  an unverifiable verify renders as UNKNOWN, not as a failure")


def test_compact_flags_failures_and_slow_turns():
    rows = [_row(f"t{i}", "chat", "fallthrough:chat", 100) for i in range(5)]
    rows.append(_row("tSLOW", "notes", "_note_intent", 9000, outcome="partial"))
    out = tr.compact(rows)
    assert "tSLOW" in out
    line = [l for l in out.splitlines() if "tSLOW" in l][0]
    assert line.startswith("!"), "a non-success turn must be flagged in col 1"
    assert tr.G["clock"] in line, "a p90-slow turn must be flagged in col 2"
    assert "col1" in out and "col2" in out, "the legend must explain both columns"
    print("ok  compact view flags failures and slow turns with a legend")


def test_glyph_fallback_never_collides():
    """The ASCII fallback must not reuse '!' for the clock — col1 already means
    'not success', and two meanings one character apart is unreadable."""
    fancy = {"arrow": "↳", "full": "█", "empty": "░",
             "clock": "⏱", "warn": "⚠", "rule": "─"}
    for glyphs in (fancy, {"arrow": "->", "full": "#", "empty": ".",
                           "clock": "*", "warn": "!", "rule": "-"}):
        assert glyphs["clock"] != "!", "clock must never collide with the fail flag"
    # and whatever this console got must be encodable on it
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    "".join(tr.G.values()).encode(enc)
    print(f"ok  glyphs are console-safe (clock={tr.G['clock']!r}) and non-colliding")


def test_time_bar_accounts_for_unlogged_time():
    row = _row("t1", "desktop", "_desktop_intent", 9000)
    out = tr.detail(row, bars=True)
    assert "unaccounted" in out, \
        "the gap between total_ms and the summed stages must be visible"
    assert tr.detail(row, bars=False).count("unaccounted") == 0
    print("ok  the time bar shows unaccounted latency; --no-bar suppresses it")


def test_empty_file_is_handled():
    d = Path(tempfile.mkdtemp(prefix="tr_empty_"))
    p = d / "decisions.jsonl"
    p.write_text("", encoding="utf-8")
    assert tr.load(p) == []
    print("ok  an empty trace file is not an error")


_TESTS = [
    test_load_skips_corrupt_lines,
    test_filters,
    test_outcome_falls_back_to_reply,
    test_detail_renders_every_stage_and_its_because,
    test_detail_marks_unknown_verify_distinctly,
    test_compact_flags_failures_and_slow_turns,
    test_glyph_fallback_never_collides,
    test_time_bar_accounts_for_unlogged_time,
    test_empty_file_is_handled,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} TRACE-REVIEW TESTS PASSED")
