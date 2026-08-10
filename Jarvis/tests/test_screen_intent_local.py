"""
Broadened screen-control intent (feat/local-screen-routing).

Live bug: conversational cursor phrasing ("move your cursor down ... and click
the G") slipped past _screen_control_intent, fell to the brain, and escalated to
the cloud smart lane — which can't click anything and broke character. The intent
matcher now catches a click embedded after a cursor preamble (only when the
cursor/mouse is explicitly named, so compound commands aren't hijacked), keeping
these LOCAL on screen_click. Run:  python -m tests.test_screen_intent_local
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice import loop


def test_embedded_click_after_cursor_preamble_stays_local():
    cases = {
        "move your cursor down with the white background and click the G":
            ("screen_click", "G"),
        "use your cursor and click the Google Sign In button":
            ("screen_click", "Google Sign In button"),
        "use the cursor, click the library button":
            ("screen_click", "library button"),
        "with your mouse, tap the settings icon":
            ("screen_click", "settings icon"),
    }
    for text, exp in cases.items():
        assert loop._screen_control_intent(text) == exp, \
            f"{text!r} -> {loop._screen_control_intent(text)!r}"
    print("ok  embedded click after a cursor preamble routes to local screen_click")


def test_start_anchored_and_scroll_still_work():
    assert loop._screen_control_intent("click the submit button") == \
        ("screen_click", "submit button")
    assert loop._screen_control_intent("press enter") == ("screen_press", "enter")
    assert loop._screen_control_intent("move your cursor and scroll down") == \
        ("screen_scroll", "down")
    assert loop._screen_control_intent("scroll up") == ("screen_scroll", "up")
    print("ok  start-anchored click/press and scroll still resolve")


def test_trailing_conversational_clause_trimmed():
    assert loop._screen_control_intent(
        "use your cursor to click the login button then tell me what happens") == \
        ("screen_click", "login button")
    print("ok  trailing 'then ...' clause trimmed from the click target")


def test_compound_and_nonscreen_not_hijacked():
    # No cursor/mouse signal -> the embedded-click search must NOT fire, so these
    # fall through (None) to normal local handling instead of a bogus click.
    for text in ("open chrome and click login",
                 "what do you think about the weather",
                 "tell me a joke",
                 "launch valorant"):
        assert loop._screen_control_intent(text) is None, \
            f"{text!r} must not be hijacked -> {loop._screen_control_intent(text)!r}"
    print("ok  compound/non-screen utterances are not hijacked into a click")


_TESTS = [
    test_embedded_click_after_cursor_preamble_stays_local,
    test_start_anchored_and_scroll_still_work,
    test_trailing_conversational_clause_trimmed,
    test_compound_and_nonscreen_not_hijacked,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} SCREEN-INTENT-LOCAL TESTS PASSED")
