"""
Launch-vs-stream routines + Twitch placeholder fix (feat/confirm-and-routines
TASK 2).

- "launch valorant" runs launch_valorant ONLY (never opens Twitch/OBS).
- "stream valorant" runs the streaming chain (start_stream).
- open_twitch_chat sources the channel from JARVIS_TWITCH_CHANNEL and FAILS
  HONESTLY when unset — it never opens a ".../CHANNEL/chat" placeholder.
- The known-bad valorant seed is migrated; user-customized routines are not.
Run:  python -m tests.test_launch_vs_stream
"""

import importlib
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _fresh_store():
    """A store backed by a throwaway routines.json (never touch the real one)."""
    from routines import store
    fd, path = tempfile.mkstemp(suffix="_routines.json")
    os.close(fd)
    os.unlink(path)
    store.ROUTINES_FILE = path
    return store, path


def test_launch_routine_is_launch_only():
    store, path = _fresh_store()
    try:
        store.seed_defaults()
        actions = store.load()["valorant"]["actions"]
        tools = [a["tool"] for a in actions]
        assert tools == ["launch_valorant"], tools
        assert "open_twitch_chat" not in tools, "launch must NOT open Twitch"
        print("ok  'launch valorant' routine launches the game ONLY")
    finally:
        os.path.exists(path) and os.unlink(path)


def test_stream_routine_runs_the_chain():
    store, path = _fresh_store()
    try:
        store.seed_defaults()
        sv = store.load()["stream-valorant"]
        assert sv["trigger"] == "stream valorant"
        assert sv["actions"][0]["tool"] == "start_stream"
        print("ok  'stream valorant' routine runs the streaming chain")
    finally:
        os.path.exists(path) and os.unlink(path)


def test_match_resolves_launch_and_stream_distinctly():
    store, path = _fresh_store()
    try:
        store.seed_defaults()
        from routines import engine
        # patch engine's store reference is unnecessary — it imports the module.
        ln = engine._match("launch valorant")
        st = engine._match("stream valorant")
        assert ln and ln[0] == "valorant", ln
        assert st and st[0] == "stream-valorant", st
        print("ok  launch != stream: each phrase matches its own routine")
    finally:
        os.path.exists(path) and os.unlink(path)


def test_buggy_seed_is_migrated_but_user_edits_are_not():
    store, path = _fresh_store()
    try:
        # Simulate the live machine's buggy routines.json.
        store.save({"valorant": {"trigger": "launch valorant", "actions": [
            {"tool": "launch_valorant", "args": {}},
            {"tool": "open_twitch_chat", "args": {}}]}})
        changed = store.seed_defaults()
        assert "valorant" in changed, "buggy seed must be repaired"
        assert [a["tool"] for a in store.load()["valorant"]["actions"]] == \
            ["launch_valorant"]
        # A user-CUSTOMIZED valorant routine must be left alone.
        store2, path2 = _fresh_store()
        custom = {"trigger": "launch valorant", "actions": [
            {"tool": "launch_valorant", "args": {}},
            {"tool": "obs_scene", "args": {}}]}
        store2.save({"valorant": custom})
        store2.seed_defaults()
        assert store2.load()["valorant"]["actions"] == custom["actions"], \
            "user customization must not be clobbered"
        os.path.exists(path2) and os.unlink(path2)
        print("ok  known-bad seed migrated; user-customized routine preserved")
    finally:
        os.path.exists(path) and os.unlink(path)


def test_twitch_fails_honestly_when_unconfigured():
    from tools import registry, bootstrap
    bootstrap.register_all()
    # No channel configured.
    os.environ.pop("JARVIS_TWITCH_CHANNEL", None)
    os.environ.pop("TWITCH_CHAT_URL", None)
    import tools.config as cfg
    importlib.reload(cfg)
    import tools.browser as browser
    importlib.reload(browser)
    try:
        browser._open_twitch_chat()
        assert False, "should have raised when no channel configured"
    except registry.ToolError as e:
        assert "no twitch channel configured" in str(e).lower(), str(e)
    print("ok  open_twitch_chat fails honestly with no channel (no placeholder)")


def test_twitch_url_built_from_channel():
    os.environ["JARVIS_TWITCH_CHANNEL"] = "mickbird"
    os.environ.pop("TWITCH_CHAT_URL", None)
    import tools.config as cfg
    importlib.reload(cfg)
    assert cfg.twitch_chat_url() == "https://www.twitch.tv/popout/mickbird/chat", \
        cfg.twitch_chat_url()
    # A leftover CHANNEL placeholder override is treated as unconfigured.
    os.environ["TWITCH_CHAT_URL"] = "https://www.twitch.tv/popout/CHANNEL/chat"
    importlib.reload(cfg)
    assert cfg.twitch_chat_url() == "https://www.twitch.tv/popout/mickbird/chat"
    os.environ.pop("JARVIS_TWITCH_CHANNEL", None)
    os.environ.pop("TWITCH_CHAT_URL", None)
    importlib.reload(cfg)
    print("ok  twitch_chat_url built from channel; 'CHANNEL' placeholder ignored")


_TESTS = [
    test_launch_routine_is_launch_only,
    test_stream_routine_runs_the_chain,
    test_match_resolves_launch_and_stream_distinctly,
    test_buggy_seed_is_migrated_but_user_edits_are_not,
    test_twitch_fails_honestly_when_unconfigured,
    test_twitch_url_built_from_channel,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} LAUNCH-VS-STREAM TESTS PASSED")
