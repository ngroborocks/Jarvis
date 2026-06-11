"""
Confirm gate (Phase 4 safety contract, built out per Neil's approval list).

Any action flagged risky is STAGED here instead of executed: Jarvis asks
"…shall I proceed, sir?", and only an explicit yes on the NEXT utterance runs
the staged callable. Anything else (no / cancel / a different request) drops
it. One pending action at a time; it expires after TTL seconds so a stale
"yes" minutes later can't fire something forgotten.

Deterministic and LLM-free: the gate itself is never the model's judgment.
Currently gated: window_close (can lose unsaved work) and the project-handoff
dispatch (spends agent budget). New risky tools opt in via stage().
"""

import time
from typing import Callable

_TTL_S = 45.0

_pending: dict | None = None

_YES = ("yes", "yeah", "yep", "confirm", "confirmed", "do it", "go ahead",
        "proceed", "sure", "affirmative", "please do")
_NO = ("no", "nope", "cancel", "don't", "do not", "stop", "never mind",
       "nevermind", "negative", "abort")


def stage(description: str, fn: Callable[[], str]) -> str:
    """Stage `fn` behind a confirmation. Returns the question to speak."""
    global _pending
    _pending = {"desc": description, "fn": fn, "t0": time.time()}
    return f"{description} — shall I proceed, sir?"


def pending() -> bool:
    global _pending
    if _pending and time.time() - _pending["t0"] > _TTL_S:
        _pending = None
    return _pending is not None


def resolve(user_text: str) -> str | None:
    """Call when a confirmation is pending. Returns the spoken result if the
    utterance resolved it (ran or cancelled), or None if the utterance was
    unrelated (caller should drop the pending action and handle it normally)."""
    global _pending
    if not pending():
        return None
    t = user_text.strip().lower().rstrip(".!? ")
    t = " ".join(t.replace(",", " ").split())     # "no, cancel" -> "no cancel"
    p = _pending
    if any(t == y or t.startswith(y + " ") for y in _YES):
        _pending = None
        try:
            return p["fn"]()
        except Exception as e:
            return f"That failed, sir. ({type(e).__name__}: {e})"
    if any(t == n or t.startswith(n + " ") for n in _NO):
        _pending = None
        return "Cancelled, sir."
    _pending = None                    # unrelated utterance -> drop silently
    return None
