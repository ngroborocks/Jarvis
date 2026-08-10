"""
Tool-honesty tests (Task 1). Offline; subprocess/resolve patched so nothing
actually launches. Confirms: a failed app_open reports FAILURE (not success); an
unverifiable `start ...` launch reports "couldn't confirm" (not success); the
honesty wrapper classifies failure/unconfirmed/success and can never run a gated
tool; the bridge speaks a launch failure honestly instead of handing it to the
model. Run:  python -m tests.test_tool_honesty
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap
from tools import desktop as desk
from dispatch import honesty, bridge


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_honesty_")))


def test_app_open_unknown_app_fails_not_success():
    desk._resolve_app = lambda q: None
    desk._site_lookup = lambda q: None
    try:
        desk._app_open("totallymadeupapp")
        assert False, "unknown app must NOT report success"
    except registry.ToolError as e:
        assert "couldn't find an app" in str(e)
    print("ok  app_open: unknown app -> explicit FAILURE, never a false success")


def test_app_open_unverifiable_start_reports_unconfirmed():
    desk._resolve_app = lambda q: "start ms-settings:"
    desk.subprocess.Popen = lambda *a, **k: None        # no real launch
    out = desk._app_open("settings")
    assert "couldn't confirm" in out.lower()
    assert "now open" not in out.lower() and "is running" not in out.lower()
    print("ok  app_open: unverifiable `start` -> 'couldn't confirm', not success")


def test_app_open_real_target_is_truthful_success():
    # A real file OUTSIDE the protected Jarvis folder (sys.executable is inside
    # it, so rule #8 would refuse — a good sign the guard works).
    real = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
    desk._resolve_app = lambda q: real
    desk._verify_launched = lambda cmd: None        # verification unavailable here
    launched = []
    desk.subprocess.Popen = lambda *a, **k: launched.append(a) or None
    out = desk._app_open("the prompt")
    assert out == "Opening the prompt, sir." and launched, "real target should launch"
    print("ok  app_open: resolved REAL target -> truthful success")


def test_app_open_unknown_opens_site_says_website():
    desk._resolve_app = lambda q: None
    desk._site_lookup = lambda q: "https://example.com"
    opened = []
    desk.webbrowser.open_new_tab = lambda u: opened.append(u)
    out = desk._app_open("some service")
    assert "website" in out.lower() and opened == ["https://example.com"]
    print("ok  app_open: site fallback says 'website' (not implying the app ran)")


def test_honesty_wrapper_classifies():
    registry.register("ok_tool", lambda x=None: "Opening it, sir.")
    registry.register("unsure_tool", lambda x=None: "I did it but couldn't confirm.")

    def _boom(x=None):
        raise registry.ToolError("nope, not found")
    registry.register("bad_tool", _boom)
    assert honesty.run_tool_honestly("ok_tool").verdict == honesty.SUCCESS
    assert honesty.run_tool_honestly("unsure_tool").verdict == honesty.UNCONFIRMED
    bad = honesty.run_tool_honestly("bad_tool")
    assert bad.verdict == honesty.FAILURE and "not found" in bad.message
    print("ok  honesty wrapper: success / unconfirmed / failure classified")


def test_honesty_wrapper_cannot_run_gated():
    bootstrap.register_all()
    assert registry.get("web_search").gated is True
    out = honesty.run_tool_honestly("web_search", "anything")  # no allow_gated
    assert out.verdict == honesty.FAILURE and "gated" in out.message.lower()
    print("ok  honesty wrapper can never run a gated tool")


def test_bridge_speaks_launch_failure_not_fallback():
    _temp_vault()
    bootstrap.register_all()

    def _boom(name):
        raise registry.ToolError(
            "I couldn't find an app called 'zzz' installed on this machine, sir.")
    registry.register("app_open", _boom)
    fb = []
    out = bridge.handle("open zzz", lambda t: fb.append(t) or "FALLBACK")
    assert "couldn't find an app" in out and fb == [], \
        "a launch failure must be spoken honestly, not handed to the model"
    print("ok  bridge: launch failure spoken honestly, model not consulted")


_TESTS = [
    test_app_open_unknown_app_fails_not_success,
    test_app_open_unverifiable_start_reports_unconfirmed,
    test_app_open_real_target_is_truthful_success,
    test_app_open_unknown_opens_site_says_website,
    test_honesty_wrapper_classifies,
    test_honesty_wrapper_cannot_run_gated,
    test_bridge_speaks_launch_failure_not_fallback,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} TOOL-HONESTY TESTS PASSED")
