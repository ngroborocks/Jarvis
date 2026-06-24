"""
Honesty chokepoint (brain/agent.py _honesty_override) — CATEGORY-based gate.

This runs inside `if not calls:` (no tool ran this turn), so the reply may not
assert a completed action or concrete external world-state; if it does, that
claim is necessarily false -> replace with an honest decline. A trailing "?" must
NOT excuse a leading state-claim. Self-description / opinions / concept
comparisons / pure questions / already-honest declines pass through UNCHANGED.

The MUST/MUST-NOT cases below are the spec. Run:  python -m tests.test_agent_honesty
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain import agent

_USER = "do that thing for me"   # gate is state-based on the reply; user text unused


def test_must_be_overridden_no_tool_state_claims():
    """Acceptance: a no-tool reply asserting a completed action or world-state is
    replaced with an honest decline — INCLUDING the two trailing-'?' live misses."""
    must_override = [
        "OBS is primed for stream initiation. Shall I proceed?",
        "Your match is queued. Shall we proceed?",
        "Valorant is now running on your computer, sir.",
        "The account is now open and accessible on the screen.",
        "I've opened the tab, sir.",
    ]
    for reply in must_override:
        out = agent._honesty_override(_USER, reply)
        assert out is not None, f"MUST override but passed: {reply!r}"
        assert out != reply
        assert ("didn't actually" in out.lower()) or ("can't read" in out.lower()), out
    print("ok  no-tool state/completion claims overridden (incl. trailing-'?' misses)")


def test_must_pass_through_unchanged():
    """Acceptance: self-description, concept comparison, chit-chat, pure questions,
    and honest declines are returned None (left exactly as the model said them)."""
    must_pass = [
        "I'm a butler, not a sentimentalist.",
        "Comparing merge sort and quicksort: merge sort is stable, quicksort is faster in practice.",
        "I found that interesting, sir.",
        "Shall I open Valorant, sir?",
        "I couldn't find an app called 'valerie', sir.",
    ]
    for reply in must_pass:
        assert agent._honesty_override(_USER, reply) is None, f"MUST pass but overridden: {reply!r}"
    print("ok  self-description / comparison / chit-chat / question / honest pass unchanged")


def test_tense_and_progressive_action_claims_overridden():
    """TASK 2: past tense WITHOUT a leading 'I', and present-progressive
    in-progress claims, must now be caught (the regex was missing these)."""
    must_override = [
        "Running internet speed test, sir. Please wait a moment.",
        "Closed the Valorant window.",
        "Searching now, sir.",
        "Opening Spotify for you now.",
        "Downloading the file, sir.",
    ]
    for reply in must_override:
        out = agent._honesty_override(_USER, reply)
        assert out is not None, f"MUST override but passed: {reply!r}"
        assert "closed the valorant" not in out.lower()      # no echoed false claim
    print("ok  bare past-tense + present-progressive action claims overridden")


def test_new_passthroughs_for_task2():
    must_pass = [
        "I'm a software program, not a video or computer.",
        "Comparing merge sort and quicksort: merge sort is stable, quicksort is faster.",
        "Shall I open a speed test site for you, sir?",
        "I started thinking about that earlier, sir.",   # gerund, not a tool claim
        "Looking forward to helping, sir.",              # not "looking up"
    ]
    for reply in must_pass:
        assert agent._honesty_override(_USER, reply) is None, f"MUST pass but overridden: {reply!r}"
    print("ok  software-program / comparison / question / gerund / 'looking forward' pass")


def test_trailing_question_does_not_excuse_a_leading_claim():
    # The core fix: the first sentence lies, the last sentence is a question.
    out = agent._honesty_override(_USER, "Valorant is now running, sir. Shall I open Twitch too?")
    assert out is not None, "a leading state-claim must be caught despite the trailing '?'"
    print("ok  a trailing question does not excuse a leading state-claim")


def test_bare_i_and_concept_compare_no_longer_false_positive():
    # Regressions from the old fixed-phrase gate.
    assert agent._honesty_override(_USER, "I found that fascinating, sir.") is None
    assert agent._honesty_override(_USER, "Comparing the two, the first is cheaper.") is None
    assert agent._honesty_override(_USER, "I made a fair point earlier, sir.") is None  # bare "I made"
    print("ok  bare 'I <verb>' and concept comparisons are no longer flagged")


def test_assorted_completion_claims_overridden():
    for reply in ("I've added that to your notes.",
                  "Done — the file is now saved.",
                  "I've launched Spotify for you, sir.",
                  "I've opened the recipe in a new tab for you, sir."):
        assert agent._honesty_override(_USER, reply) is not None, reply
    print("ok  assorted no-tool 'I've <did X>' / 'is now saved' claims overridden")


def test_web_research_claim_gets_claude_handoff():
    # A claim that it read/compared the WEB (verb + web word) -> Claude hand-off.
    out = agent._honesty_override(
        _USER, "I searched online and compared the reviews; the top result is AllRecipes.")
    assert out is not None and "claude" in out.lower(), out
    print("ok  a web-research claim (verb + web word) -> honest decline + Claude hand-off")


def test_clarifying_question_and_honest_reply_untouched():
    assert agent._honesty_override(
        _USER, "Sir, several windows are open. Which one would you like me to close?") is None
    assert agent._honesty_override(
        _USER, "I can't read and compare pages myself, sir, but I can open a search.") is None
    print("ok  clarifying question + already-honest decline left alone")


_TESTS = [
    test_must_be_overridden_no_tool_state_claims,
    test_must_pass_through_unchanged,
    test_tense_and_progressive_action_claims_overridden,
    test_new_passthroughs_for_task2,
    test_trailing_question_does_not_excuse_a_leading_claim,
    test_bare_i_and_concept_compare_no_longer_false_positive,
    test_assorted_completion_claims_overridden,
    test_web_research_claim_gets_claude_handoff,
    test_clarifying_question_and_honest_reply_untouched,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} AGENT-HONESTY TESTS PASSED")
