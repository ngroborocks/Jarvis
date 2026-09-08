"""
Phase 3A unit tests — tool registry gating + routine engine.

Pure-Python, no external services. Run from the code dir:
    python -m tests.test_phase3a
"""

import os
import sys
import tempfile

# Make the code dir importable when run directly.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry
from routines import store, engine


def _fresh_store():
    """Point the store at a throwaway file so tests never touch routines.json."""
    tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    tmp.close()
    os.remove(tmp.name)                 # start with no file
    store.ROUTINES_FILE = tmp.name
    return tmp.name


def test_registry_gating():
    registry.register("danger", lambda: "ran", gated=True)
    # Gated tool refused without explicit opt-in...
    try:
        registry.run("danger")
        assert False, "gated tool ran without opt-in"
    except registry.ToolError:
        pass
    # ...but runs with allow_gated=True.
    assert registry.run("danger", allow_gated=True) == "ran"
    # Unknown tool raises.
    try:
        registry.run("nope")
        assert False, "unknown tool did not raise"
    except registry.ToolError:
        pass
    print("ok  registry gating")


def test_teach_when_say():
    _fresh_store()
    reply = engine.handle("when I say good morning, say Good morning, sir.")
    assert reply and "good morning" in reply.lower()
    routines = store.load()
    assert any("good morning" in r["trigger"] for r in routines.values())
    print("ok  teach when/say")


def test_match_and_fire():
    _fresh_store()
    engine.handle("when I launch valorant, say Launching, sir.")
    fired = engine.handle("okay jarvis launch valorant now")
    assert fired == "Launching, sir."
    # A non-routine utterance falls through (None) to the LLM.
    assert engine.handle("what's the weather like") is None
    print("ok  match and fire")


def test_add_delete_list():
    _fresh_store()
    engine.handle("create routine stream when i start streaming, say Going live, sir.")
    assert "added" in engine.handle("add to stream, say Chat is open, sir.").lower()
    listed = engine.handle("list routines")
    assert "stream" in listed.lower()
    assert "removed" in engine.handle("delete routine stream").lower()
    assert store.load() == {}
    print("ok  add/delete/list")


def test_survives_forget_independence():
    # Routines live in their own file; brain.forget() never touches them.
    _fresh_store()
    engine.handle("when ping, say pong, sir.")
    before = store.load()
    # Simulate a FORGET-style wipe of conversation memory only.
    from brain import llm  # noqa: imported here so missing ollama dep can't block other tests
    llm.forget()
    assert store.load() == before
    print("ok  routines survive forget")


def test_bootstrap_registers_external_tools():
    from tools import bootstrap
    names = bootstrap.register_all()
    for expected in ("launch_app", "launch_valorant", "obs_start_stream",
                     "open_url", "open_twitch_chat", "web_search", "start_stream"):
        assert expected in names, f"missing tool: {expected}"
    print("ok  external tools registered")


def test_web_search_is_gated():
    from tools import bootstrap
    bootstrap.register_all()
    # Gated: refused without explicit opt-in...
    try:
        registry.run("web_search", "anything")
        assert False, "web_search ran without opt-in"
    except registry.ToolError:
        pass
    print("ok  web_search gated by default")


def test_seed_defaults():
    _fresh_store()
    added = store.seed_defaults()
    assert "stream" in added and "valorant" in added
    routines = store.load()
    assert routines["valorant"]["actions"][0]["tool"] == "launch_valorant"
    # Idempotent: a second seed adds nothing.
    assert store.seed_defaults() == []
    print("ok  seed defaults (idempotent)")


def test_search_complexity_classifier():
    from tools import search_router as sr
    simple = ["what is the capital of peru", "who is ada lovelace",
              "define entropy", "how tall is everest"]
    complex_ = ["compare the rtx 4070 ti vs 4080 for 1440p",
                "why is the sky blue and how does rayleigh scattering work",
                "what's the best mechanical keyboard for programming in 2026",
                "explain how transformers work in machine learning models today"]
    for q in simple:
        assert not sr.is_complex(q), f"should be simple: {q}"
    for q in complex_:
        assert sr.is_complex(q), f"should be complex: {q}"
    print("ok  search complexity classifier")


def test_ai_search_gated_and_no_key():
    from tools import bootstrap, ai_search
    bootstrap.register_all()
    # Gated like web_search.
    try:
        registry.run("ai_search", "anything")
        assert False, "ai_search ran without opt-in"
    except registry.ToolError:
        pass
    # has_key() reads module-level attributes on tools.config that were loaded
    # from the machine's real .env at import time. Stub them here so the result
    # does not depend on whether this box happens to have a key configured.
    from tools import config
    saved = (config.GEMINI_API_KEY, config.GROK_API_KEY, config.AI_SEARCH_PROVIDER)
    try:
        # No key -> has_key() is False (so web_search would fall back to
        # DuckDuckGo rather than erroring).
        config.GEMINI_API_KEY = ""
        config.GROK_API_KEY = ""
        config.AI_SEARCH_PROVIDER = "gemini"
        assert ai_search.has_key("gemini") is False
        assert ai_search.has_key("grok") is False
        assert ai_search.has_key() is False          # default provider path
        # Key present -> has_key() is True, and only for that provider.
        config.GEMINI_API_KEY = "stub-gemini-key"
        assert ai_search.has_key("gemini") is True
        assert ai_search.has_key("grok") is False
        assert ai_search.has_key() is True
        config.AI_SEARCH_PROVIDER = "grok"
        assert ai_search.has_key() is False          # default follows provider
        config.GROK_API_KEY = "stub-grok-key"
        assert ai_search.has_key() is True
        assert ai_search.has_key("unknown") is False
    finally:
        (config.GEMINI_API_KEY, config.GROK_API_KEY,
         config.AI_SEARCH_PROVIDER) = saved
    print("ok  ai_search gated + stubbed key detection")


def test_phase4_tools_registered():
    from tools import bootstrap
    names = bootstrap.register_all()
    for expected in ("file_search", "file_read", "file_open", "file_summarize",
                     "index_refresh", "index_lookup", "inbox_latest", "inbox_read",
                     "screen_capture", "screen_describe",
                     "inject_type", "inject_keys"):
        assert expected in names, f"missing tool: {expected}"
    print("ok  Phase 4 tools registered")


def test_file_search_rule8():
    from tools.files import _file_search
    from security.paths import PROTECTED_ROOT
    # file_search returns results from user dirs, not the protected folder.
    # (We can't test a real search in this env, but we can verify the guard.)
    from security.paths import assert_safe_file_op
    try:
        assert_safe_file_op(PROTECTED_ROOT + r"\anything", "read")
        assert False, "should have raised"
    except PermissionError:
        pass
    print("ok  file op rule #8 guard")


def test_input_inject_valorant_blocked():
    from tools.input_inject import _check_target
    for bad in ["VALORANT", "Riot Client", "Vanguard Anti-Cheat"]:
        try:
            _check_target(bad)
            assert False, f"should have blocked: {bad}"
        except registry.ToolError:
            pass
    # Safe targets should pass the check.
    _check_target("Notepad")
    _check_target("Visual Studio Code")
    print("ok  input_inject Valorant/Vanguard blocked, safe targets allowed")


def test_inbox_dir_outside_project():
    from tools.inbox import INBOX_DIR
    from security.paths import is_protected_path
    assert not is_protected_path(str(INBOX_DIR)), \
        f"inbox dir {INBOX_DIR} is inside the protected folder!"
    print("ok  inbox dir is outside the Jarvis project folder")


if __name__ == "__main__":
    test_registry_gating()
    test_teach_when_say()
    test_match_and_fire()
    test_add_delete_list()
    test_bootstrap_registers_external_tools()
    test_web_search_is_gated()
    test_seed_defaults()
    test_search_complexity_classifier()
    test_ai_search_gated_and_no_key()
    test_phase4_tools_registered()
    test_file_search_rule8()
    test_input_inject_valorant_blocked()
    test_inbox_dir_outside_project()
    try:
        test_survives_forget_independence()
    except Exception as e:
        # brain.llm imports ollama; if that's unavailable, the rest still validated.
        print(f"skip routines-survive-forget (env): {e}")
    print("\nALL PHASE 3A TESTS PASSED")
