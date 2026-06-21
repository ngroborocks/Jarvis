"""
Confirm-gated Claude hand-off (feat/local-screen-routing branch work).

"use/ask/send/hand ... to Claude [task]" is a hand-off the user asks for
explicitly — distinct from the immediate "Claude, <task>" address. It is
CONFIRM-GATED (dispatch spends the agent budget). "use Claude" with no task asks
what. Plain chat and "what do you think of Claude" are NOT hand-offs.
Run:  python -m tests.test_claude_handoff
"""

import inspect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice import loop


def test_handoff_with_task_extracts_task():
    cases = {
        "use claude to find recipes": "find recipes",
        "ask claude what the weather is": "what the weather is",
        "send it to claude to compare prices": "compare prices",
        "hand this over to claude and write the email": "write the email",
        "go ahead and use claude to fix my trading bot": "fix my trading bot",
    }
    for text, task in cases.items():
        assert loop._claude_handoff(text) == task, f"{text!r} -> {loop._claude_handoff(text)!r}"
    print("ok  'use/ask/send/hand ... to Claude <task>' extracts the task")


def test_handoff_without_task_is_empty_string():
    for text in ("use claude", "send this to claude", "hand this to claude",
                 "ask claude"):
        assert loop._claude_handoff(text) == "", f"{text!r} should be '' (ask what)"
    print("ok  bare hand-off ('use Claude') returns '' so Jarvis asks what")


def test_non_handoff_returns_none():
    for text in ("claude, find recipes", "hey claude do this",
                 "what do you think of claude", "tell me a joke",
                 "use the cursor to click the button"):
        assert loop._claude_handoff(text) is None, f"{text!r} must not be a hand-off"
    print("ok  immediate 'Claude, X', chat, and non-Claude utterances aren't hand-offs")


def test_handoff_is_confirm_gated_in_routing():
    src = inspect.getsource(loop.run)
    assert "claude_handoff is not None" in src, "hand-off must be in the routing chain"
    assert "confirm.stage" in src and "to Claude" in src, \
        "hand-off must stage a confirm before dispatching"
    print("ok  hand-off routes through the confirm gate before dispatch")


_TESTS = [
    test_handoff_with_task_extracts_task,
    test_handoff_without_task_is_empty_string,
    test_non_handoff_returns_none,
    test_handoff_is_confirm_gated_in_routing,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} CLAUDE-HANDOFF TESTS PASSED")
