"""
Honest-fallback + optional suggestion tests (Task 4). Offline; vault temp;
web_search stubbed (never a real network call). Confirms: a failed launch never
fabricates an app name; the web suggestion is OFF by default (no gated call);
when enabled it only SUGGESTS (never launches) and logs the gated call. Run:
    python -m tests.test_app_suggest
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap
from dispatch import app_suggest, bridge, log as dlog


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_suggest_")))


def test_failure_message_never_fabricates():
    # The honest failure is a fixed template — it never invents an app name like
    # "Valorant Riot Client QSearch Online".
    from tools import desktop as desk
    desk._resolve_app = lambda q: None
    desk._site_lookup = lambda q: None
    try:
        desk._app_open("zxqv made up thing")
        assert False
    except registry.ToolError as e:
        msg = str(e)
    assert msg == ("I couldn't find an app called 'zxqv made up thing' "
                   "installed on this machine, sir.")
    print("ok  failure message is a fixed honest template, never fabricated")


def test_suggest_off_by_default_makes_no_call():
    os.environ.pop("JARVIS_APP_SUGGEST", None)
    calls = []
    registry.register("web_search",
                      lambda q, **k: calls.append(q) or "SHOULD NOT BE CALLED",
                      gated=True)
    assert app_suggest.maybe_suggest("riot") is None
    assert calls == [], "no gated call may fire when suggestion is OFF"
    print("ok  suggestion OFF by default -> no gated web_search call")


def test_suggest_when_enabled_only_suggests_and_logs():
    _temp_vault()
    os.environ["JARVIS_APP_SUGGEST"] = "1"
    launched = []
    registry.register("web_search",
                      lambda q, **k: "RiotClientServices.exe (Riot Client)", gated=True)
    registry.register("app_open", lambda name: launched.append(name) or "launched")
    registry.register("launch_valorant", lambda: launched.append("valorant") or "launched")
    try:
        out = app_suggest.maybe_suggest("riiot clint")
    finally:
        os.environ.pop("JARVIS_APP_SUGGEST", None)
    assert out and "web suggests" in out.lower() and "want me" in out.lower()
    assert launched == [], "a suggestion must NEVER launch anything"
    # The gated call is logged like any dispatch decision.
    rec = dlog.read_records()[-1]
    assert rec["chosen_skill"] == "web_search" and "riiot clint" in rec["raw_request"]
    print("ok  enabled suggestion: suggests + logs gated call, never launches")


def test_bridge_failure_appends_suggestion_when_enabled():
    _temp_vault()
    bootstrap.register_all()
    os.environ["JARVIS_APP_SUGGEST"] = "1"
    launched = []

    def _fail(name):
        raise registry.ToolError(
            "I couldn't find an app called 'wuzzle' installed on this machine, sir.")
    registry.register("app_open", _fail)
    registry.register("web_search", lambda q, **k: "maybe Bumble or Puzzle app", gated=True)
    try:
        out = bridge.handle("open wuzzle", lambda t: launched.append(t) or "FALLBACK")
    finally:
        os.environ.pop("JARVIS_APP_SUGGEST", None)
    assert "couldn't find an app" in out          # honest failure preserved (-> ask-and-learn)
    assert "web suggests" in out.lower()           # plus the suggestion
    assert launched == [], "must not launch or fall back to the model"
    print("ok  bridge: failure keeps honest line + appends suggestion; never launches")


def test_web_search_stays_gated():
    bootstrap.register_all()
    assert registry.get("web_search").gated is True
    from brain import agent
    assert "web_search" not in agent._SAFE_TOOLS
    from dispatch import safe_tools
    assert "web_search" not in safe_tools.SAFE_TOOLS
    print("ok  web_search stays gated and out of every _SAFE_TOOLS set")


_TESTS = [
    test_failure_message_never_fabricates,
    test_suggest_off_by_default_makes_no_call,
    test_suggest_when_enabled_only_suggests_and_logs,
    test_bridge_failure_appends_suggestion_when_enabled,
    test_web_search_stays_gated,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} APP-SUGGEST TESTS PASSED")
