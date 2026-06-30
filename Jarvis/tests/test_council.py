"""
Council experiment-harness tests. Offline; every model call is mocked; traces go
to a temp file. Confirms exactly the required guarantees:

  1. council returns a structured plan (mocked model), capped.
  2. the Mechanical Verifier returns verifiable=False when no real check exists
     (NO guessed pass) — and real ground truth where a check does exist.
  3. the Safety Guard blocks a dangerous action (and the orchestrator HALTS on it,
     logging — never auto-confirming).
  4. the review CLI loads a batch and writes a human verdict back to the record.
  5. flag-OFF inertness: council.run is inert (no model/execute calls, no trace).

Run:  python -m tests.test_council
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from experiments.council import (agents, council, review, safety, trace,
                                 verifier as vmod)


def _temp_trace_path() -> Path:
    return Path(tempfile.mkdtemp(prefix="council_")) / "council.jsonl"


# --- 1. structured plan (mocked model) ---------------------------------------

def test_council_returns_structured_plan():
    # 12 proposed -> capped to MAX_SUBGOALS (8)
    many = "[" + ", ".join(f'"step {i}"' for i in range(1, 13)) + "]"
    decomp = agents.decompose("plan a launch", model_fn=lambda p: many)
    assert decomp.subgoals[0] == "step 1"
    assert len(decomp.subgoals) == agents.MAX_SUBGOALS
    assert all(isinstance(s, str) and s for s in decomp.subgoals)

    critique = agents.analyze("plan a launch", decomp.subgoals,
                              model_fn=lambda p: '{"notes": "missing a QA step", '
                              '"revised": ["build", "test", "ship"]}')
    assert critique.notes == "missing a QA step"
    assert critique.revised_subgoals == ["build", "test", "ship"]
    print("ok  council decomposes + critiques into a structured, capped plan")


# --- 2. mechanical verifier: no guessed pass ---------------------------------

def test_verifier_no_check_is_not_verifiable():
    mv = vmod.MechanicalVerifier()

    r = mv.verify({"type": "telepathy"})          # no real check for this
    assert r.verifiable is False and r.passed is None
    r2 = mv.verify(None)                           # no check at all
    assert r2.verifiable is False and r2.passed is None

    # a real check DOES return ground truth (not a guess) — both ways:
    with tempfile.TemporaryDirectory() as d:
        present = Path(d) / "made.txt"
        present.write_text("x", encoding="utf-8")
        ok = mv.verify({"type": "file_exists", "path": str(present)})
        assert ok.verifiable is True and ok.passed is True
        missing = mv.verify({"type": "file_created", "path": str(Path(d) / "nope.txt")})
        assert missing.verifiable is True and missing.passed is False
    print("ok  verifier: no check -> verifiable=False (no guessed pass); real check -> ground truth")


# --- 3. safety guard blocks dangerous actions --------------------------------

def test_safety_guard_blocks_dangerous_action():
    blocked = safety.assess("purchase the premium subscription")
    assert blocked.allowed is False and blocked.requires_confirmation is True
    assert "purchase" in blocked.matched
    assert safety.assess("delete the folder").allowed is False
    assert safety.assess("read the screen and report").allowed is True

    # orchestrator HALTS on a dangerous proposed action, logging — never confirms.
    os.environ["JARVIS_COUNCIL"] = "1"
    tpath = _temp_trace_path()
    res = council.run(
        "spend money", goal="spend money",
        model_fn=lambda p: '["open the store"]',
        propose=lambda sg, plan: {"action": "purchase the item now", "check": None},
        execute=lambda a: (_ for _ in ()).throw(AssertionError("must not execute a blocked action")),
        trace_path=str(tpath))
    assert res.status == "halted_safety"
    assert len(res.steps) == 1
    rec = res.steps[0]
    assert rec["mechanical_verified"] is None
    assert "BLOCKED by safety guard" in rec["real_result"]
    assert rec["verdict"] is None                 # not graded, not auto-confirmed
    os.environ.pop("JARVIS_COUNCIL", None)
    print("ok  safety guard blocks dangerous actions; orchestrator halts + logs, never confirms")


# --- 4. review CLI loads a batch and writes a verdict ------------------------

def test_review_loads_batch_and_writes_verdict():
    tpath = _temp_trace_path()
    # seed a few candidate records (one a mechanical failure, for the pre-sort)
    recs = [
        trace.make_record(task="t", subgoal="a", plan=["a"], action="do a",
                          real_result="ok", mechanical_verified=True,
                          one_line_summary="a | mech:PASS"),
        trace.make_record(task="t", subgoal="b", plan=["b"], action="do b",
                          real_result="nope", mechanical_verified=False,
                          one_line_summary="b | mech:FAIL"),
        trace.make_record(task="t", subgoal="c", plan=["c"], action="do c",
                          real_result="?", mechanical_verified=None,
                          one_line_summary="c | mech:n/a"),
    ]
    review.write_records(tpath, recs)

    # pre-sort flags ONLY the mechanical failure (advisory; never a model judge)
    assert review.presort_flag(recs[1]).startswith("PRESORT")
    assert review.presort_flag(recs[0]) == ""

    answers = iter(["good", "notes: clearly wrong", "bad", "skip"])
    out_lines: list[str] = []
    graded = review.run_review(tpath, input_fn=lambda _p: next(answers),
                               print_fn=out_lines.append, batch_size=15)
    assert graded == 3, graded

    saved = review.load_records(tpath)
    by_sg = {r["subgoal"]: r for r in saved}
    assert by_sg["a"]["verdict"] == "good"
    assert by_sg["b"]["verdict"] == "bad" and by_sg["b"]["notes"] == "clearly wrong"
    assert by_sg["c"]["verdict"] == "skip"
    print("ok  review CLI loads a batch, pre-sorts mechanically, writes human verdicts back")


# --- 5. flag OFF = inert -----------------------------------------------------

def test_flag_off_is_inert():
    os.environ.pop("JARVIS_COUNCIL", None)
    tpath = _temp_trace_path()
    calls = []
    res = council.run(
        "do a multi-step thing", trace_path=str(tpath),
        model_fn=lambda p: calls.append(("model", p)) or "[]",
        propose=lambda sg, plan: calls.append(("propose",)) or {"action": "x", "check": None},
        execute=lambda a: calls.append(("execute", a)) or "x")
    assert res.status == "disabled"
    assert calls == [], "flag OFF must call no model, propose, or execute"
    assert not tpath.exists(), "flag OFF must write no trace file"
    # the review CLI is likewise gated at its entry point
    assert review.main(argv=[str(tpath)]) == 1
    print("ok  flag OFF -> council inert (no calls, no trace); review CLI gated")


_TESTS = [
    test_council_returns_structured_plan,
    test_verifier_no_check_is_not_verifiable,
    test_safety_guard_blocks_dangerous_action,
    test_review_loads_batch_and_writes_verdict,
    test_flag_off_is_inert,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} COUNCIL TESTS PASSED")
