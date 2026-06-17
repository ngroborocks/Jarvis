"""
Dispatcher tests (Tasks 2 + 3). Fully offline: the model call is injected, the
vault is a temp dir. Confirms end-to-end routing writes a well-formed record,
captures confidence/alternatives, keeps the safe set ungated, validates emitted
tool names (with retry), and deterministically routes "open/launch X" to the
local app-launch tool instead of web search. Run:
    python -m tests.test_dispatch_router
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap
from dispatch import router, safe_tools, log as dlog


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_router_")))


def _fake_tool_call(*names):
    return {"message": {"content": "",
                        "tool_calls": [{"function": {"name": n, "arguments": {}}}
                                       for n in names]}}


def test_end_to_end_record_is_well_formed():
    _temp_vault()
    bootstrap.register_all()
    res = router.route("focus the editor window",
                       chat_fn=lambda m, t: _fake_tool_call("window_focus"))
    assert res.chosen_skill == "window_focus" and res.route_kind == "model"
    recs = dlog.read_records()
    assert len(recs) == 1
    rec = recs[0]
    assert tuple(rec.keys()) == dlog.SCHEMA
    assert rec["raw_request"] == "focus the editor window"
    assert rec["chosen_skill"] == "window_focus"
    assert rec["model_id"] == router.MODEL_ID
    assert rec["outcome_placeholder"] == dlog.OUTCOME_UNLABELLED
    print("ok  end-to-end route writes one schema-correct dispatch_log record")


def test_confidence_and_alternatives_captured():
    _temp_vault()
    bootstrap.register_all()
    res = router.route("do something",
                       chat_fn=lambda m, t: _fake_tool_call("window_focus",
                                                            "note_read"))
    assert res.chosen_skill == "window_focus"
    assert res.alternatives_considered == ["note_read"]
    assert isinstance(res.confidence, float) and 0.1 <= res.confidence <= 0.95
    res2 = router.route("thanks",
                        chat_fn=lambda m, t: {"message": {"content": "anytime, sir"}})
    assert res2.chosen_skill == "chat" and res2.confidence is None
    print("ok  confidence estimated; alternatives captured; chat -> placeholder")


def test_routing_error_still_logs():
    _temp_vault()
    bootstrap.register_all()

    def _boom(messages, tools):
        raise RuntimeError("ollama down")
    res = router.route("tell me a story", chat_fn=_boom)
    assert res.chosen_skill == "chat"
    assert dlog.read_records()[-1]["raw_request"] == "tell me a story"
    print("ok  model failure still records the attempt (never crashes caller)")


# --- Task 3: open/launch X -> app_open, never web search ----------------------
def test_open_obs_routes_to_launch_not_search():
    _temp_vault()
    bootstrap.register_all()
    consulted = {"model": False}

    def spy(messages, tools, think=False):
        consulted["model"] = True                 # the fast-path should skip this
        return _fake_tool_call("browser_tab")     # even a browser/search pick is ignored
    res = router.route("open OBS", chat_fn=spy)
    assert res.route_kind == "launch-fastpath"
    assert res.chosen_skill == "app_open"
    assert res.tool_calls_made[0]["arguments"]["name"] == "OBS"
    assert consulted["model"] is False, "launch should not consult the model"
    names = [c["name"] for c in res.tool_calls_made]
    assert "web_search" not in names and "browser_tab" not in names
    assert dlog.read_records()[-1]["chosen_skill"] == "app_open"
    print("ok  'open OBS' -> app_open launch fast-path, never web search")


def test_launch_variants_and_search_not_hijacked():
    _temp_vault()
    bootstrap.register_all()
    for phrase, target in (("launch obs", "obs"), ("start Spotify", "Spotify"),
                           ("run notepad", "notepad"), ("fire up discord", "discord")):
        res = router.route(phrase,
                           chat_fn=lambda m, t, think=False: _fake_tool_call("browser_tab"))
        assert res.chosen_skill == "app_open", f"{phrase!r} should launch"
        assert res.tool_calls_made[0]["arguments"]["name"] == target
    # Explicit search intent must NOT be hijacked by the launch path.
    res = router.route("search for obs studio",
                       chat_fn=lambda m, t, think=False: _fake_tool_call("note_read"))
    assert res.route_kind == "model", "explicit search must not be a launch"
    # And a service word ("open my email") is left for the model, not app_open.
    res2 = router.route("open my email",
                        chat_fn=lambda m, t, think=False: {"message": {"content": "ok"}})
    assert res2.route_kind == "model"
    print("ok  launch verbs -> app_open; search + service words not hijacked")


def test_web_search_never_offered_so_cannot_be_chosen():
    bootstrap.register_all()
    offered = {s["function"]["name"] for s in router._schemas()}
    for gated in ("web_search", "ai_search", "ask_grok", "ask_gemini"):
        assert gated not in offered
    print("ok  web search is never offered to the model (gated, excluded)")


# --- Task 2: validate emitted names against the registry, retry on invalid ----
def test_invalid_tool_name_triggers_retry():
    _temp_vault()
    bootstrap.register_all()
    calls = []

    def flaky(messages, tools, think=False):
        calls.append(1)
        # 1st response: a hallucinated tool; 2nd: a real one.
        return _fake_tool_call("teleport") if len(calls) == 1 \
            else _fake_tool_call("window_list")
    res = router.route("do the thing", chat_fn=flaky)
    assert len(calls) == 2, "an invalid name must trigger a retry"
    assert res.chosen_skill == "window_list"
    assert "teleport" in res.invalid_names
    print("ok  invalid tool name -> one retry; valid name on retry wins")


def test_persistently_invalid_name_falls_back_to_chat_and_logs():
    _temp_vault()
    bootstrap.register_all()

    def always_bad(messages, tools, think=False):
        return _fake_tool_call("teleport")
    res = router.route("zap the thing", chat_fn=always_bad)
    assert res.chosen_skill == "chat", "unknown tool must not be executed"
    assert res.valid is False and "teleport" in res.invalid_names
    assert dlog.read_records()[-1]["raw_request"] == "zap the thing"
    print("ok  persistently invalid name -> chat fallback, not executed, still logged")


# --- safety invariants --------------------------------------------------------
def test_safe_set_has_no_gated_tool():
    bootstrap.register_all()
    assert safe_tools.verify_no_gated() == []
    assert "dispatch_log_append" in safe_tools.SAFE_TOOLS
    assert registry.get("dispatch_log_append").gated is False
    print("ok  SAFE_TOOLS contains no gated tool; log tool present + ungated")


def test_brain_safe_tools_not_mutated():
    from brain import agent
    assert "dispatch_log_append" not in agent._SAFE_TOOLS, \
        "brain._SAFE_TOOLS must remain untouched (protected file)"
    assert set(agent._SAFE_TOOLS).issubset(set(safe_tools.SAFE_TOOLS))
    print("ok  brain._SAFE_TOOLS untouched; dispatcher set is a superset")


_TESTS = [
    test_end_to_end_record_is_well_formed,
    test_confidence_and_alternatives_captured,
    test_routing_error_still_logs,
    test_open_obs_routes_to_launch_not_search,
    test_launch_variants_and_search_not_hijacked,
    test_web_search_never_offered_so_cannot_be_chosen,
    test_invalid_tool_name_triggers_retry,
    test_persistently_invalid_name_falls_back_to_chat_and_logs,
    test_safe_set_has_no_gated_tool,
    test_brain_safe_tools_not_mutated,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} DISPATCH-ROUTER TESTS PASSED")
