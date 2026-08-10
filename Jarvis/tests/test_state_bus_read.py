"""
UI state_bus.read() robustness tests (Task 4). The overlay reads the state file
every frame; a missing / locked / partially-written file must NOT crash it —
read() returns the last-known good state (or the idle default) instead. Run:
    python -m tests.test_state_bus_read
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import state_bus


def _point_at(path):
    state_bus.STATE_FILE = path
    state_bus._last_read = None              # reset the last-known cache per test


def test_missing_file_returns_default_no_crash():
    _point_at(os.path.join(tempfile.mkdtemp(), "nope.json"))
    out = state_bus.read()
    assert isinstance(out, dict) and "state" in out
    print("ok  missing state file -> idle default, no crash")


def test_partial_or_corrupt_json_does_not_crash():
    p = os.path.join(tempfile.mkdtemp(), "state.json")
    with open(p, "w", encoding="utf-8") as f:
        f.write('{"state": "speaking", "tokens_per')   # truncated mid-write
    _point_at(p)
    out = state_bus.read()
    assert isinstance(out, dict) and "state" in out     # didn't raise
    print("ok  partial/corrupt JSON -> safe dict, no crash")


def test_returns_last_known_after_a_good_read():
    p = os.path.join(tempfile.mkdtemp(), "state.json")
    _point_at(p)
    # First, a good read establishes last-known.
    full = state_bus._default()
    full["state"] = "thinking"
    with open(p, "w", encoding="utf-8") as f:
        json.dump(full, f)
    good = state_bus.read()
    assert good["state"] == "thinking"
    # Now corrupt the file mid-write: read() returns the LAST-KNOWN, not idle.
    with open(p, "w", encoding="utf-8") as f:
        f.write("{ broken")
    after = state_bus.read()
    assert after["state"] == "thinking", "should hold last-known state, not flicker"
    print("ok  transient read failure -> returns last-known state (no flicker)")


def test_read_never_raises_on_locked_dir():
    # Point at a path whose parent is a file (open() fails) — must not raise.
    base = tempfile.mkdtemp()
    blocker = os.path.join(base, "blocker")
    open(blocker, "w").close()
    _point_at(os.path.join(blocker, "state.json"))      # parent is a file
    out = state_bus.read()
    assert isinstance(out, dict) and "state" in out
    print("ok  unreadable path -> safe default, never raises")


def test_overlay_loop_guards_the_read():
    import inspect
    from ui import overlay
    src = inspect.getsource(overlay.run)
    assert "except KeyboardInterrupt:" in src and "state_bus.read()" in src
    print("ok  overlay run loop guards the state read (clean exit on Ctrl+C)")


_TESTS = [
    test_missing_file_returns_default_no_crash,
    test_partial_or_corrupt_json_does_not_crash,
    test_returns_last_known_after_a_good_read,
    test_read_never_raises_on_locked_dir,
    test_overlay_loop_guards_the_read,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} STATE-BUS-READ TESTS PASSED")
