"""
Confirmation-gate tests (feat/confirm-and-routines TASK 1). The gate is the
SAFETY mechanism, so this is strict. Reproduces the live bug: "please proceed
with closing" / "okay proceed" / a wake-prefixed yes used to be DROPPED, the
brain then lost the thread. Run:  python -m tests.test_confirm_gate
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import confirm


def _stage():
    confirm._pending = None
    ran = {"v": False}

    def fn():
        ran["v"] = True
        return "The notepad window is closed, sir."

    q = confirm.stage("Closing the notepad window", fn)
    assert q.endswith("shall I proceed, sir?"), q
    return ran


def test_affirmatives_execute_the_held_action():
    for phrase in ("yes", "proceed", "go ahead", "do it", "confirm",
                   "please proceed with closing", "okay proceed", "yep",
                   "yeah go for it", "hey jarvis, yes", "sure, do it",
                   "okay", "alright proceed then"):
        ran = _stage()
        r = confirm.resolve(phrase)
        assert ran["v"] is True and r and "closed" in r, f"{phrase!r} -> {r!r}"
        assert confirm.pending() is False, f"{phrase!r} left a stale pending"
    print("ok  affirmatives (incl. mid-phrase + wake-prefixed) execute the action")


def test_affirmative_is_never_ignored():
    # The exact live-bug phrase must NOT be dropped.
    ran = _stage()
    r = confirm.resolve("please proceed with closing")
    assert ran["v"] is True and r and "closed" in r, r
    print("ok  'please proceed with closing' executes (was dropped before)")


def test_negatives_cancel_and_discard():
    for phrase in ("no", "cancel", "stop", "never mind", "nope",
                   "no leave it open", "don't", "abort that"):
        ran = _stage()
        r = confirm.resolve(phrase)
        assert ran["v"] is False and r == "Cancelled, sir.", f"{phrase!r} -> {r!r}"
        assert confirm.pending() is False
    print("ok  negatives cancel and discard the held action")


def test_negative_wins_over_mixed_reply():
    # Safety: never execute a destructive action on an unclear/mixed reply.
    ran = _stage()
    r = confirm.resolve("yes — actually no, stop")
    assert ran["v"] is False and r == "Cancelled, sir.", r
    print("ok  negative wins on a mixed reply (safe default = don't run)")


def test_ambiguous_reasks_once_then_drops_no_infinite_loop():
    ran = _stage()
    # First ambiguous reply: re-ask, action still held.
    r1 = confirm.resolve("what time is it")
    assert r1 is not None and "yes or no" in r1.lower(), r1
    assert confirm.pending() is True, "re-ask must keep the action pending"
    assert ran["v"] is False
    # Second ambiguous reply: drop, return None (caller handles fresh).
    r2 = confirm.resolve("what's the weather")
    assert r2 is None, r2
    assert confirm.pending() is False, "must drop after one re-ask (no loop)"
    assert ran["v"] is False
    print("ok  ambiguous re-asks exactly once, then drops (no infinite loop)")


def test_reask_then_confirm_still_runs():
    ran = _stage()
    assert confirm.resolve("hmm") is not None          # re-ask
    r = confirm.resolve("yes")                          # now confirm
    assert ran["v"] is True and r and "closed" in r, r
    print("ok  a yes after a re-ask still executes the held action")


def test_stale_pending_expires():
    ran = _stage()
    confirm._pending["t0"] -= (confirm._TTL_S + 1)      # age it past the TTL
    assert confirm.pending() is False
    assert confirm.resolve("yes") is None               # too late to fire
    assert ran["v"] is False
    print("ok  a stale pending action expires and a late yes can't fire it")


_TESTS = [
    test_affirmatives_execute_the_held_action,
    test_affirmative_is_never_ignored,
    test_negatives_cancel_and_discard,
    test_negative_wins_over_mixed_reply,
    test_ambiguous_reasks_once_then_drops_no_infinite_loop,
    test_reask_then_confirm_still_runs,
    test_stale_pending_expires,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} CONFIRM-GATE TESTS PASSED")
