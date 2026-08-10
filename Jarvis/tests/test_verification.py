"""
Launch-verification tests (Task 3). Offline; subprocess + psutil patched.
Confirms: where verification is available the success claim depends on it
(process appears -> "Opening"; no process -> "couldn't confirm"); where it isn't
available/enabled (None) it falls back to Task-1 honest success; verification
only DOWNGRADES, never fabricates. Run:  python -m tests.test_verification
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import desktop as desk

_REAL = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
_REAL_VERIFY = desk._verify_launched          # capture before any test stubs it


def _no_launch():
    desk.subprocess.Popen = lambda *a, **k: None


def test_verified_launch_reports_success():
    _no_launch()
    desk._resolve_app = lambda q: _REAL
    desk._verify_launched = lambda cmd: True
    assert desk._app_open("a thing") == "Opening a thing, sir."
    print("ok  verified launch -> confident 'Opening'")


def test_unverified_launch_reports_couldnt_confirm():
    _no_launch()
    desk._resolve_app = lambda q: _REAL
    desk._verify_launched = lambda cmd: False
    out = desk._app_open("a thing")
    assert "couldn't confirm" in out.lower() and "started a thing" in out.lower()
    assert "now open" not in out.lower()
    print("ok  unverified launch -> honest 'couldn't confirm' (not a false success)")


def test_verification_unavailable_falls_back_to_honest_success():
    _no_launch()
    desk._resolve_app = lambda q: _REAL
    desk._verify_launched = lambda cmd: None          # can't verify
    assert desk._app_open("a thing") == "Opening a thing, sir."
    print("ok  verification unavailable -> Task-1 honest success (real target launched)")


def test_verify_launched_disabled_returns_none():
    os.environ["JARVIS_LAUNCH_VERIFY"] = "off"
    try:
        assert _REAL_VERIFY(_REAL) is None
    finally:
        os.environ.pop("JARVIS_LAUNCH_VERIFY", None)
    print("ok  JARVIS_LAUNCH_VERIFY=off -> verification disabled (None)")


def test_verify_launched_matches_process(monkeypatch=None):
    os.environ.pop("JARVIS_LAUNCH_VERIFY", None)
    os.environ["JARVIS_LAUNCH_VERIFY_TIMEOUT"] = "0.2"

    class _P:
        def __init__(self, name):
            self.info = {"name": name}

    import psutil
    orig = psutil.process_iter
    try:
        psutil.process_iter = lambda attrs=None: [_P("cmd.exe"), _P("explorer.exe")]
        assert _REAL_VERIFY(r"C:\Windows\System32\cmd.exe") is True
        psutil.process_iter = lambda attrs=None: [_P("explorer.exe")]
        assert _REAL_VERIFY(r"C:\Windows\System32\cmd.exe") is False
    finally:
        psutil.process_iter = orig
        os.environ.pop("JARVIS_LAUNCH_VERIFY_TIMEOUT", None)
    print("ok  _verify_launched: process present -> True; absent -> False")


_TESTS = [
    test_verified_launch_reports_success,
    test_unverified_launch_reports_couldnt_confirm,
    test_verification_unavailable_falls_back_to_honest_success,
    test_verify_launched_disabled_returns_none,
    test_verify_launched_matches_process,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} VERIFICATION TESTS PASSED")
