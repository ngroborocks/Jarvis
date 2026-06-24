"""
Per-turn trace logging (data collection only). A turn records its REAL tool
calls via the registry buffer and writes exactly one well-formed JSONL record to
vault/traces/smartlane.jsonl, with real_result + an outcome derived from the tool
results (not the reply wording). Run:  python -m tests.test_trace_logging
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import launcher  # noqa: F401  (load .env like the real app)
from tools import registry
from dispatch import trace
from memory import vault


def _lines(path):
    with open(path, encoding="utf-8") as f:
        return [ln for ln in f.read().splitlines() if ln.strip()]


def test_turn_writes_exactly_one_valid_record_with_real_result_and_outcome():
    registry.stop_trace()                         # clean any prior state
    registry.register("_trace_ok", lambda x: f"did {x}")

    def _boom(*a):
        raise registry.ToolError("nope")
    registry.register("_trace_fail", _boom)

    with tempfile.TemporaryDirectory() as d:
        saved = vault.VAULT_DIR
        vault.VAULT_DIR = Path(d)
        try:
            # --- simulate a turn: tools run THROUGH the registry, get recorded ---
            registry.start_trace()
            registry.run("_trace_ok", "thing")
            try:
                registry.run("_trace_fail")
            except registry.ToolError:
                pass
            tool_calls = registry.stop_trace()
            assert len(tool_calls) == 2, tool_calls
            assert tool_calls[0]["real_result"] == "did thing" and tool_calls[0]["ok"] is True
            assert tool_calls[1]["ok"] is False and "nope" in tool_calls[1]["real_result"]

            trace.append_turn(heard="do a thing for me", lane="agent",
                              route_reason="agent", model="qwen3:30b-a3b",
                              tool_calls=tool_calls, spoken_reply="Done, sir.")
            trace.flush()

            lines = _lines(trace.trace_file())
            assert len(lines) == 1, f"expected exactly one record, got {len(lines)}"
            rec = json.loads(lines[0])              # must be valid JSON
            for k in ("ts", "heard", "lane", "route_reason", "model",
                      "tool_calls", "spoken_reply", "outcome"):
                assert k in rec, f"missing field {k!r}"
            assert rec["heard"] == "do a thing for me" and rec["lane"] == "agent"
            assert rec["tool_calls"][0]["name"] == "_trace_ok"
            assert rec["tool_calls"][0]["real_result"] == "did thing"
            assert rec["outcome"] == "partial"      # one ok, one fail
        finally:
            vault.VAULT_DIR = saved
    print("ok  one valid JSONL record per turn with real_result + derived outcome")


def test_outcome_is_from_real_results_not_reply_wording():
    assert trace.outcome_of([]) == "success"                       # no-tool turn
    assert trace.outcome_of([{"ok": True}]) == "success"
    assert trace.outcome_of([{"ok": True}, {"ok": False}]) == "partial"
    assert trace.outcome_of([{"ok": False}, {"ok": False}]) == "fail"
    print("ok  outcome derived from real tool results (success/partial/fail)")


def test_registry_buffer_records_only_between_start_and_stop():
    registry.stop_trace()                         # ensure off
    registry.register("_trace_noop", lambda: "x")
    registry.run("_trace_noop")                   # not recording -> ignored
    registry.start_trace()
    registry.run("_trace_noop")
    buf = registry.stop_trace()
    assert len(buf) == 1 and buf[0]["name"] == "_trace_noop", buf
    registry.run("_trace_noop")                   # after stop -> ignored
    assert registry.stop_trace() == []
    print("ok  registry trace records only between start/stop (no cross-turn leak)")


_TESTS = [
    test_turn_writes_exactly_one_valid_record_with_real_result_and_outcome,
    test_outcome_is_from_real_results_not_reply_wording,
    test_registry_buffer_records_only_between_start_and_stop,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} TRACE-LOGGING TESTS PASSED")
