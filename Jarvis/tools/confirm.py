"""
Confirm gate (Phase 4 safety contract, built out per Neil's approval list).

Any action flagged risky is STAGED here instead of executed: Jarvis asks
"…shall I proceed, sir?", and only an explicit yes on a LATER utterance runs
the staged callable. A no cancels it; a genuinely ambiguous reply re-asks ONCE
and is then dropped (the input is handled fresh) so the gate can never loop
forever. One pending action at a time; it expires after TTL seconds so a stale
"yes" minutes later can't fire something forgotten.

Deterministic and LLM-free: the gate itself is never the model's judgment.
Yes/no are matched as WHOLE WORDS ANYWHERE in the reply — "please proceed with
closing", "okay, go ahead" and a wake-prefixed "Hey Jarvis, yes" all resolve,
which the earlier start-of-utterance-only match silently dropped (and then the
brain lost the thread). NEGATIVES WIN over affirmatives: on a mixed or unclear
reply the safe default is NOT to run the destructive action.

Currently gated: window_close (can lose unsaved work) and the project-handoff
dispatch (spends agent budget). New risky tools opt in via stage().
"""

import re
import time
from typing import Callable

_TTL_S = 45.0

_pending: dict | None = None

# Affirmatives are the RISKY direction (they execute), so this stays a tight set
# of unambiguous confirmations. Negatives are the SAFE direction, so they can be
# broader. Both are matched as whole words anywhere in the reply.
_YES = ("yes", "yeah", "yep", "yup", "confirm", "confirmed", "do it",
        "go ahead", "go for it", "proceed", "affirmative", "please do",
        "ok", "okay", "sure", "alright", "all right", "sounds good")
_NO = ("no", "nope", "cancel", "cancelled", "don't", "do not", "never mind",
       "nevermind", "negative", "abort", "stop", "leave it", "forget it",
       "not now", "no thanks")

_YES_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in _YES) + r")\b")
_NO_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in _NO) + r")\b")


def stage(description: str, fn: Callable[[], str]) -> str:
    """Stage `fn` behind a confirmation. Returns the question to speak."""
    global _pending
    _pending = {"desc": description, "fn": fn, "t0": time.time(),
                "reasked": False}
    return f"{description} — shall I proceed, sir?"


def pending() -> bool:
    global _pending
    if _pending and time.time() - _pending["t0"] > _TTL_S:
        _pending = None
    return _pending is not None


def resolve(user_text: str) -> str | None:
    """Call when a confirmation is pending. Returns the spoken result if the
    utterance resolved it (ran / cancelled / re-asked), or None if it was
    ambiguous a second time — the caller should then handle the input fresh
    (the pending action has been dropped). Never loops forever: at most one
    re-ask before the pending action is discarded."""
    global _pending
    if not pending():
        return None
    t = " ".join(user_text.strip().lower().replace(",", " ").split())
    p = _pending

    # Safety: a negative anywhere wins, even alongside a yes ("yes — no, stop").
    if _NO_RE.search(t):
        _pending = None
        return "Cancelled, sir."
    if _YES_RE.search(t):
        _pending = None
        try:
            return p["fn"]()
        except Exception as e:
            return f"That failed, sir. ({type(e).__name__}: {e})"

    # Neither yes nor no: ambiguous. Re-ask ONCE (keep the action pending so the
    # next reply can still confirm it), then drop it so we never re-ask forever.
    if not p.get("reasked"):
        p["reasked"] = True
        return (f"Sorry sir, I didn't catch a yes or no — shall I proceed with "
                f"{p['desc'][0].lower() + p['desc'][1:]}? Yes or no.")
    _pending = None                    # ambiguous twice -> drop, handle fresh
    return None
