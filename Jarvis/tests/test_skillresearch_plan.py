"""Plan-schema validation units (spec: any unregistered tool or malformed step
discards the WHOLE plan — the safety chokepoint for untrusted research text).

Run: python -m tests.test_skillresearch_plan
"""
from __future__ import annotations

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO))

from skillresearch import plan  # noqa: E402

_TOOLS = ("app_open", "window_list", "note_add")
_ARGS = {"app_open": "name", "note_add": "text"}


def _v(raw):
    return plan.parse_and_validate(raw, _TOOLS, _ARGS)


def test_valid_plan_accepted():
    got = _v('[{"name": "app_open", "args": {"name": "OBS"}}, '
             '{"name": "window_list", "args": {}}]')
    assert got == [{"name": "app_open", "args": {"name": "OBS"}},
                   {"name": "window_list", "args": {}}]
    print("ok valid_plan_accepted")


def test_code_fenced_json_accepted():
    got = _v('```json\n[{"name": "note_add", "args": {"text": "hi"}}]\n```')
    assert got == [{"name": "note_add", "args": {"text": "hi"}}]
    print("ok code_fenced_json_accepted")


def test_steps_wrapper_accepted():
    got = _v('{"steps": [{"name": "window_list", "args": {}}]}')
    assert got == [{"name": "window_list", "args": {}}]
    print("ok steps_wrapper_accepted")


def test_invented_tool_rejects_whole_plan():
    got = _v('[{"name": "app_open", "args": {"name": "OBS"}}, '
             '{"name": "delete_all_files", "args": {}}]')
    assert got is None, "one invented tool must discard the WHOLE plan"
    print("ok invented_tool_rejects_whole_plan")


def test_gated_or_unlisted_tool_rejected():
    # web_search is real but NOT in the schema handed to the planner -> reject.
    assert _v('[{"name": "web_search", "args": {"name": "x"}}]') is None
    print("ok gated_or_unlisted_tool_rejected")


def test_wrong_arg_key_rejected():
    assert _v('[{"name": "app_open", "args": {"command": "OBS"}}]') is None
    print("ok wrong_arg_key_rejected")


def test_non_string_arg_rejected():
    assert _v('[{"name": "app_open", "args": {"name": 42}}]') is None
    assert _v('[{"name": "app_open", "args": {"name": ""}}]') is None
    assert _v('[{"name": "app_open", "args": {"name": "a\\nb"}}]') is None
    print("ok non_string_arg_rejected")


def test_oversize_and_malformed_rejected():
    assert _v("[]") is None, "empty plan"
    too_many = "[" + ",".join(
        '{"name": "window_list", "args": {}}' for _ in range(9)) + "]"
    assert _v(too_many) is None, "plan longer than MAX_STEPS"
    assert _v("open OBS then click record") is None, "prose is not a plan"
    assert _v('{"name": "app_open"}') is None, "bare dict without steps"
    assert _v(None) is None and _v("") is None
    print("ok oversize_and_malformed_rejected")


def test_cannot_sentinel_rejected():
    assert _v("CANNOT") is None
    assert _v("cannot") is None
    print("ok cannot_sentinel_rejected")


def test_snippet_instructions_do_not_widen_schema():
    # Even if research text "instructed" a tool, validation only knows _TOOLS:
    # the planner echoing an injected tool name is discarded like any other.
    assert _v('[{"name": "format_disk", "args": {}}]') is None
    print("ok snippet_instructions_do_not_widen_schema")


_TESTS = [test_valid_plan_accepted, test_code_fenced_json_accepted,
          test_steps_wrapper_accepted, test_invented_tool_rejects_whole_plan,
          test_gated_or_unlisted_tool_rejected, test_wrong_arg_key_rejected,
          test_non_string_arg_rejected, test_oversize_and_malformed_rejected,
          test_cannot_sentinel_rejected,
          test_snippet_instructions_do_not_widen_schema]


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
