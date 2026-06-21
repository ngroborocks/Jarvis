"""
Routine-lane tests (Task 1). The routine lane must NEVER return an empty/silent
reply: a match either runs its actions and confirms honestly, fails honestly, or
(no runnable actions) falls through to normal dispatch. Run:
    python -m tests.test_routine_lane
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry
from routines import engine, store


def test_launch_action_speaks_its_result_not_silent():
    # The original bug: a launch_valorant-only routine ran but returned "".
    registry.register("launch_valorant", lambda: "Launching Valorant, sir.")
    routine = {"trigger": "launch valorant",
               "actions": [{"tool": "launch_valorant", "args": {}}]}
    out = engine._run_actions(routine)
    assert out == "Launching Valorant, sir.", repr(out)
    print("ok  launch action -> speaks the tool's real result (not silent)")


def test_failed_action_reports_honestly_not_empty():
    def _boom():
        raise registry.ToolError("Valorant isn't installed where I looked, sir.")
    registry.register("launch_valorant", _boom)
    out = engine._run_actions({"trigger": "x",
                               "actions": [{"tool": "launch_valorant", "args": {}}]})
    assert out and "couldn't finish" in out.lower() and "isn't installed" in out
    print("ok  failing action -> honest failure, never empty")


def test_side_effect_tool_with_no_output_confirms():
    registry.register("obs_scene", lambda name=None: "")     # runs, returns nothing
    out = engine._run_actions({"trigger": "x",
                               "actions": [{"tool": "obs_scene", "args": {"name": "Game"}}]})
    assert out == "Done, sir."
    print("ok  silent side-effect tool -> 'Done, sir.' confirmation (not empty)")


def test_no_runnable_actions_falls_through():
    assert engine._run_actions({"trigger": "x", "actions": []}) is None
    assert engine._run_actions({"trigger": "x", "actions": [{"args": {}}]}) is None
    print("ok  no runnable actions -> None (caller falls through, not silent)")


def test_handle_launch_valorant_end_to_end():
    fired = []
    registry.register("launch_valorant",
                      lambda: fired.append(1) or "Launching Valorant, sir.")
    orig = store.load
    try:
        store.load = lambda: {"valorant": {
            "trigger": "launch valorant",
            "actions": [{"tool": "launch_valorant", "args": {}}]}}
        out = engine.handle("Jarvis, launch Valorant")
    finally:
        store.load = orig
    assert out == "Launching Valorant, sir." and fired == [1]
    print("ok  handle('launch Valorant') fires launch_valorant + speaks (lane=routine fixed)")


def test_handle_empty_routine_falls_through_to_dispatch():
    orig = store.load
    try:
        # A routine matches the phrase but has no runnable actions.
        store.load = lambda: {"ghost": {"trigger": "launch valorant", "actions": []}}
        out = engine.handle("launch valorant")
    finally:
        store.load = orig
    assert out is None, "an empty routine must fall through, not swallow the command"
    print("ok  empty matched routine -> falls through to normal dispatch")


def test_no_routine_path_returns_empty_string():
    # Across the failure/success/empty cases, the engine never yields "".
    registry.register("launch_valorant", lambda: "ok")
    for routine in (
        {"actions": [{"tool": "launch_valorant"}]},
        {"actions": []},
        {"actions": [{"tool": "say", "args": {"text": "hi"}}]},
    ):
        r = engine._run_actions(routine)
        assert r is None or (isinstance(r, str) and r != ""), repr(r)
    print("ok  routine engine never returns an empty string")


_TESTS = [
    test_launch_action_speaks_its_result_not_silent,
    test_failed_action_reports_honestly_not_empty,
    test_side_effect_tool_with_no_output_confirms,
    test_no_runnable_actions_falls_through,
    test_handle_launch_valorant_end_to_end,
    test_handle_empty_routine_falls_through_to_dispatch,
    test_no_routine_path_returns_empty_string,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} ROUTINE-LANE TESTS PASSED")
