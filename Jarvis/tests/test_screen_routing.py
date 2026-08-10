"""
Screen-routing tests (Task 1). Screen/cursor/desktop CONTROL must route to the
LOCAL screen tools, never the cloud smart lane. These assert the deterministic
fast-path `_screen_control_intent` (which the voice loop checks BEFORE the brain/
smart-lane) catches the action and names a local screen tool; and that pure
knowledge requests are left for the brain. Run:
    python -m tests.test_screen_routing
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice import loop
from tools import registry, bootstrap

_SCREEN_TOOLS = {"screen_click", "screen_type", "screen_press", "screen_scroll"}


def test_use_the_cursor_click_routes_local():
    # The exact live-failure phrasing + variants -> local screen_click.
    for phrase in (
        "use the cursor, click on the library button",
        "use the cursor to click the library button",
        "Jarvis, use the cursor and click on the library button please",
        "click the library button",
        "with the mouse click the library button",
    ):
        intent = loop._screen_control_intent(phrase)
        assert intent is not None, f"{phrase!r} must route locally, not smart lane"
        assert intent[0] == "screen_click", f"{phrase!r} -> {intent}"
        assert "library button" in intent[1].lower()
    print("ok  'use the cursor, click the library button' -> local screen_click")


def test_scroll_type_press_route_local():
    assert loop._screen_control_intent("scroll down") == ("screen_scroll", "down")
    assert loop._screen_control_intent("use the mouse and scroll up") == ("screen_scroll", "up")
    assert loop._screen_control_intent("type my password") == ("screen_type", "my password")
    assert loop._screen_control_intent("press enter") == ("screen_press", "enter")
    assert loop._screen_control_intent("use the cursor to scroll down")[0] == "screen_scroll"
    print("ok  scroll / type / press route to local screen tools")


def test_intents_name_real_local_tools():
    bootstrap.register_all()
    for phrase in ("click the start button", "scroll down", "type hello there",
                   "press tab"):
        tool, _arg = loop._screen_control_intent(phrase)
        assert tool in _SCREEN_TOOLS
        t = registry.get(tool)
        assert t is not None and t.gated is False, f"{tool} must be a local ungated tool"
    print("ok  every screen intent names a registered, ungated local tool")


def test_type_into_window_is_not_screen_type():
    # "type X into Y" is the inject_type lane, NOT screen_type at focus.
    assert loop._screen_control_intent("type my notes into notepad") is None
    print("ok  'type X into Y' left for the inject lane, not screen_type")


def test_knowledge_requests_not_hijacked():
    # Pure knowledge/reasoning must NOT be captured by the screen fast-path
    # (those legitimately go to the brain / smart lane).
    for phrase in ("what is the capital of France",
                   "explain how a transformer works",
                   "use chrome to search for cat videos",
                   "what's on my mind"):
        assert loop._screen_control_intent(phrase) is None, phrase
    print("ok  knowledge/reasoning requests are not hijacked by screen routing")


def test_screen_intent_wins_before_brain_in_loop():
    # The loop computes screen_ctl and handles it in an elif BEFORE the brain
    # fallback, and includes it in the is_special priority guard — so a matched
    # screen action never reaches agent.respond (and thus never the smart lane).
    import inspect
    src = inspect.getsource(loop.run)
    assert "elif screen_ctl is not None:" in src
    assert "screen_ctl is not None" in src.split("is_special")[1][:600]
    print("ok  screen_ctl is handled before the brain + gated into is_special")


_TESTS = [
    test_use_the_cursor_click_routes_local,
    test_scroll_type_press_route_local,
    test_intents_name_real_local_tools,
    test_type_into_window_is_not_screen_type,
    test_knowledge_requests_not_hijacked,
    test_screen_intent_wins_before_brain_in_loop,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} SCREEN-ROUTING TESTS PASSED")
