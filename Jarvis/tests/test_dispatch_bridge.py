"""
Brain-lane bridge tests (wiring). Offline; vault at a temp dir; app_open stubbed
so nothing actually launches. Confirms: "open X" executes app_open + logs and
does NOT call the fallback; "that was wrong" flags the last entry; everything
else declines to the existing handler and is logged; an app_open failure falls
back. Run:  python -m tests.test_dispatch_bridge
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap
from dispatch import bridge, log as dlog


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_bridge_")))


def _stub_app_open(result="Opening it, sir."):
    calls = []
    registry.register("app_open", lambda name: calls.append(name) or f"Opening {name}, sir.")
    return calls


def test_open_x_executes_app_open_not_fallback():
    _temp_vault()
    bootstrap.register_all()
    opened = _stub_app_open()
    fb = []
    out = bridge.handle("open OBS", lambda t: fb.append(t) or "FALLBACK")
    assert out == "Opening OBS, sir." and opened == ["OBS"]
    assert fb == [], "launch must NOT fall back to the brain"
    rec = dlog.read_records()[-1]
    assert rec["chosen_skill"] == "app_open" and rec["raw_request"] == "open OBS"
    print("ok  'open OBS' -> app_open executed + logged, no fallback")


def test_that_was_wrong_flags_last_and_skips_fallback():
    _temp_vault()
    bootstrap.register_all()
    # A prior decision exists to be flagged.
    dlog.dispatch_log_append(dlog.make_record("open OBS", "app_open"))
    fb = []
    out = bridge.handle("that was wrong", lambda t: fb.append(t) or "FALLBACK")
    assert "flagged" in out.lower() and fb == []
    assert dlog.read_records()[-1]["outcome_placeholder"] == dlog.OUTCOME_INCORRECT
    print("ok  'that was wrong' -> flags last decision, no fallback")


def test_other_requests_decline_to_fallback_and_log():
    _temp_vault()
    bootstrap.register_all()
    fb = []
    out = bridge.handle("what's the meaning of life",
                        lambda t: fb.append(t) or "42, sir.")
    assert out == "42, sir." and fb == ["what's the meaning of life"]
    rec = dlog.read_records()[-1]
    assert rec["chosen_skill"] == "agent-brain"
    assert rec["raw_request"] == "what's the meaning of life"
    print("ok  non-launch -> existing brain handles it; hand-off logged")


def test_app_open_failure_falls_back():
    _temp_vault()
    bootstrap.register_all()

    def _boom(name):
        raise registry.ToolError("no such app")
    registry.register("app_open", _boom)
    fb = []
    out = bridge.handle("launch nonexistentapp",
                        lambda t: fb.append(t) or "let me try that another way")
    assert fb == ["launch nonexistentapp"], "a failed launch must fall back"
    assert out == "let me try that another way"
    print("ok  app_open failure -> falls back to the existing brain")


def test_bridge_never_runs_a_gated_tool():
    # The only tools the bridge can invoke are app_open + the local log/flag
    # writers — all ungated. Prove app_open is ungated and nothing gated is named.
    bootstrap.register_all()
    assert registry.get("app_open").gated is False
    import inspect
    src = inspect.getsource(bridge.handle)
    assert "allow_gated" not in src
    # The only registry.run target in the bridge is the launch tool.
    assert src.count("registry.run") == 1 and "_LAUNCH_TOOL" in src
    print("ok  bridge only runs the ungated app_open; never a gated action")


_TESTS = [
    test_open_x_executes_app_open_not_fallback,
    test_that_was_wrong_flags_last_and_skips_fallback,
    test_other_requests_decline_to_fallback_and_log,
    test_app_open_failure_falls_back,
    test_bridge_never_runs_a_gated_tool,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} BRIDGE TESTS PASSED")
