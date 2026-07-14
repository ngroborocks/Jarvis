"""
Smart-lane explicit-trigger gate (brain/agent residual A, signed off 2026-06-18).

The smart lane sends an utterance to web-grounded Grok/Gemini, so per rule #6 it
must NOT fire without an explicit search trigger. `_wants_smart_lane` now also
requires the SAME `_SEARCH_INTENT` words the tool gate uses: a complex turn with
no search word stays fully local (falls through to the local tool loop, where
search_ok is likewise False). Run:  python -m tests.test_smart_lane_gate
"""

import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _agent(smart_lane="grok"):
    os.environ["JARVIS_SMART_LANE"] = smart_lane
    from brain import agent
    importlib.reload(agent)            # pick up the env on each scenario
    return agent


def test_complex_with_search_word_escalates():
    a = _agent("grok")
    for phrase in (
        "research and compare the latest economic policies of these two countries",
        "look up why interest rates rose and how that affects mortgages this year",
    ):
        assert a._wants_smart_lane(phrase) is True, f"{phrase!r} should escalate"
    print("ok  complex + explicit search word -> smart lane")


def test_complex_without_search_word_stays_local():
    a = _agent("grok")
    for phrase in (
        "why did interest rates rise and how does that affect mortgages this year",
        "compare the pros and cons of these two approaches for my situation here",
        "what do you think about the long-term consequences of this whole situation",
    ):
        assert a._wants_smart_lane(phrase) is False, f"{phrase!r} must stay local"
    print("ok  complex but NO search word -> stays local (rule #6)")


def test_action_words_always_local():
    a = _agent("grok")
    for phrase in (
        "open and launch my research folder and compare the two files inside please",
        "search and open the steam library then start a stream for me right now",
    ):
        assert a._wants_smart_lane(phrase) is False, f"{phrase!r} is an action"
    print("ok  action requests never reach the smart lane")


def test_smart_lane_off_disables_everything():
    a = _agent("off")
    assert a._wants_smart_lane(
        "research and compare the latest economic policies of these two countries"
    ) is False
    print("ok  JARVIS_SMART_LANE=off forces fully local")


def test_short_search_phrases_use_local_tool_loop():
    # <9 words: handled by the local tool loop's own search_ok gate, not the
    # smart lane (which is for genuinely complex synthesis).
    a = _agent("grok")
    for phrase in ("search the weather", "look up the capital of peru"):
        assert a._wants_smart_lane(phrase) is False, f"{phrase!r} too short for smart lane"
    print("ok  short explicit searches stay on the local tool loop")


_TESTS = [
    test_complex_with_search_word_escalates,
    test_complex_without_search_word_stays_local,
    test_action_words_always_local,
    test_smart_lane_off_disables_everything,
    test_short_search_phrases_use_local_tool_loop,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} SMART-LANE GATE TESTS PASSED")
