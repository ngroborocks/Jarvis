"""
Planner prototype tests (Layer-1 reasoning, opt-in). Offline; model/perceive/act
all mocked; vault pointed at a temp dir. Confirms exactly the four guarantees:

  1. plan() returns a structured, ordered subgoal list (mocked model).
  2. an unreachable subgoal -> honest STOP + honest spoken line, NO fabricated
     success.
  3. with JARVIS_PLANNER OFF the planner is inert (no model/tool calls) and the
     normal tool registry is untouched.
  4. each executed step writes a well-formed trace record carrying real_result +
     progressed.

Run:  python -m tests.test_planner
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents import planner
from dispatch import honesty, trace
from memory import vault
from tools import registry


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_planner_")))


def _lines(path):
    with open(path, encoding="utf-8") as f:
        return [ln for ln in f.read().splitlines() if ln.strip()]


# --- 1. planning -------------------------------------------------------------

def test_plan_returns_structured_subgoal_list():
    task = "book me a cheap flight to Tokyo next month"
    captured = {}

    def fake_model(prompt):
        captured["prompt"] = prompt
        return ('["open the browser", "reach flight search", "enter the criteria", '
                '"compare options", "report the top result"]')

    subgoals = planner.plan(task, model_fn=fake_model)
    assert subgoals == ["open the browser", "reach flight search",
                        "enter the criteria", "compare options",
                        "report the top result"], subgoals
    assert all(isinstance(s, str) and s for s in subgoals)
    assert len(subgoals) <= planner.MAX_SUBGOALS
    assert task in captured["prompt"]          # the real task was sent to the model
    print("ok  plan() returns an ordered subgoal list from the (mocked) model")


def test_plan_caps_and_tolerates_prose():
    many = "[" + ", ".join(f'"step {i}"' for i in range(1, 13)) + "]"

    def fake_model(prompt):
        return "Sure! Here is the plan:\n```json\n" + many + "\n```"

    subgoals = planner.plan("do many things", model_fn=fake_model)
    assert len(subgoals) == planner.MAX_SUBGOALS   # 12 proposed -> capped to 8
    assert subgoals[0] == "step 1" and subgoals[-1] == "step 8"
    print("ok  plan() caps at MAX_SUBGOALS and tolerates fenced/prose replies")


# --- 2. honest stop ----------------------------------------------------------

def test_loop_stops_and_reports_honestly_when_subgoal_unreachable():
    os.environ["JARVIS_PLANNER"] = "1"
    _temp_vault()
    spoken = []

    def fake_model(prompt):
        if "JSON array" in prompt:                 # the plan prompt
            return '["reach the booking page", "confirm the booking"]'
        return ('{"tool": "screen_click", "arg": "the Book button", '
                '"done": false, "reason": "need to open booking"}')

    def fake_perceive():
        return "A travel site home page with a search box. No booking page is visible."

    def fake_act(tool, arg):                        # the tool HONESTLY reports failure
        return honesty.Outcome(
            honesty.FAILURE,
            "I can't find 'the Book button' on the screen. What I do see: a search box.")

    result = planner.run_task("book the trip", model_fn=fake_model,
                              perceive=fake_perceive, act=fake_act,
                              speak=spoken.append)

    assert result.status == "stuck", result.status
    assert result.stuck_at == "reach the booking page", result.stuck_at
    assert result.spoken.startswith("I'm stuck at reach the booking page,")
    assert "the screen shows" in result.spoken and result.spoken.endswith("sir.")
    # honesty: the stop line never claims completion / success
    low = result.spoken.lower()
    assert "done" not in low and "completed" not in low and "success" not in low
    assert spoken == [result.spoken]               # spoke exactly the honest line, once
    # the REAL failure is what got recorded — not a fabricated success
    assert any((not s.progressed) and "can't find" in s.real_result
               for s in result.steps), result.steps
    trace.flush()
    os.environ.pop("JARVIS_PLANNER", None)
    print("ok  unreachable subgoal -> honest stop, no fabricated success")


# --- 3. flag OFF = inert, normal path untouched ------------------------------

def test_flag_off_is_inert_and_leaves_normal_path_untouched():
    os.environ.pop("JARVIS_PLANNER", None)
    assert planner.enabled() is False
    # importing the planner must not have added any planner-owned tool
    assert not any("planner" in n for n in registry.names())

    registry.register("_normal_cmd", lambda: "ran")   # stand-in for a normal command tool
    before = set(registry.names())

    calls = []
    result = planner.run_task(
        "do something multi-step",
        model_fn=lambda p: calls.append(("model", p)) or "[]",
        perceive=lambda: calls.append(("perceive",)) or "x",
        act=lambda t, a: calls.append(("act", t, a)) or honesty.Outcome(honesty.SUCCESS, "x"))

    assert result.status == "disabled", result.status
    assert calls == [], "flag OFF must call no model, perceive, or tool"
    assert set(registry.names()) == before, "planner must not mutate the tool registry"
    assert registry.run("_normal_cmd") == "ran"        # the normal path still works
    print("ok  flag OFF -> inert (no model/tool calls); normal command path untouched")


# --- 4. trace record is well-formed (real_result + progressed) ---------------

def test_each_step_writes_wellformed_trace_record():
    os.environ["JARVIS_PLANNER"] = "1"
    _temp_vault()

    screens = iter([
        "Desktop with icons. No browser open.",          # initial perceive
        "A browser window is now open on a blank tab.",   # after the click -> changed
    ])
    last = "A browser window is now open on a blank tab."

    def fake_perceive():
        return next(screens, last)

    n = {"i": 0}

    def fake_model(prompt):
        if "JSON array" in prompt:
            return '["open the browser"]'
        n["i"] += 1
        if n["i"] == 1:
            return ('{"tool": "screen_click", "arg": "the browser icon", '
                    '"done": false, "reason": "launch it"}')
        return '{"done": true, "reason": "the browser is open"}'

    def fake_act(tool, arg):
        return honesty.Outcome(honesty.SUCCESS,
                               "Clicked the browser icon, sir. A window opened.")

    result = planner.run_task("open my browser", model_fn=fake_model,
                              perceive=fake_perceive, act=fake_act)
    assert result.status == "completed_unverified", result.status

    trace.flush()
    recs = [json.loads(ln) for ln in _lines(trace.planner_file())]
    assert len(recs) == 2 == len(result.steps), (len(recs), len(result.steps))
    for rec in recs:
        for k in ("ts", "kind", "subgoal", "screen_state_summary", "action",
                  "real_result", "progressed"):
            assert k in rec, f"missing field {k!r}"
        assert rec["kind"] == "planner_step"
        assert rec["subgoal"] == "open the browser"
        assert isinstance(rec["progressed"], bool)
        assert isinstance(rec["real_result"], str) and rec["real_result"]
    assert any("Clicked the browser icon" in r["real_result"] for r in recs)
    os.environ.pop("JARVIS_PLANNER", None)
    print("ok  each step writes a well-formed trace record with real_result + progressed")


_TESTS = [
    test_plan_returns_structured_subgoal_list,
    test_plan_caps_and_tolerates_prose,
    test_loop_stops_and_reports_honestly_when_subgoal_unreachable,
    test_flag_off_is_inert_and_leaves_normal_path_untouched,
    test_each_step_writes_wellformed_trace_record,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} PLANNER TESTS PASSED")
