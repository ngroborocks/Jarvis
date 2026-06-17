"""
Brain-lane bridge — the single, minimal hook that makes the dispatcher live.

voice/loop.py calls `handle(user_text, fallback)` at exactly ONE place: the
brain-lane branch that previously called `brain.agent.respond` directly (after
all kill-switch / Supervisor / keyword fast-path checks have already run and
passed). It does NOT touch wake/STT/TTS/barge-in/mic-mute or any kill-switch
path — those run earlier and are unchanged.

What it adds on the brain lane, in order:
  1. Miss-flag: "that was wrong" marks the most recent dispatch decision incorrect
     (in-the-moment correction) and speaks a confirmation.
  2. Launch backstop: a deterministic "open/launch/start X" routes to the local
     app_open tool (never web search), and the decision is logged.
  3. Decline → existing behaviour: anything else is handed to `fallback`
     (brain.agent.respond, unchanged), and the hand-off is logged so every
     brain-lane turn lands in the dispatch_log as training data.

Everything here is local + append-only; it never runs a gated tool (it only ever
calls the ungated, in-`_SAFE_TOOLS` app_open, plus the local dispatch_log/miss-
flag writers). Any failure falls back to the existing brain rather than breaking
the turn.
"""

from __future__ import annotations

from typing import Callable

from tools import registry
from dispatch import log as dispatch_log
from dispatch import router
from dispatch import honesty
from dispatch.model_config import MODEL_ID

_LAUNCH_TOOL = "app_open"

# Known special cases route to their dedicated, already-working launcher instead
# of generic app_open (Task 2). e.g. "open/launch Valorant" -> launch_valorant
# (via the Riot Client; never injects input — rule #2).
_SPECIAL_LAUNCH = {"valorant": "launch_valorant"}


def _special_launch_tool(target: str):
    t = (target or "").lower()
    for kw, tool in _SPECIAL_LAUNCH.items():
        if kw in t and registry.get(tool) is not None:
            return tool
    return None


def handle(user_text: str, fallback: Callable[[str], str]) -> str:
    """Route one brain-lane turn through the dispatcher; `fallback` is the
    existing handler (brain.agent.respond) used for anything declined."""
    text = user_text or ""

    # 1) In-the-moment correction.
    try:
        if dispatch_log.is_miss_flag(text):
            return dispatch_log.flag_last()
    except Exception:
        pass                                   # never let logging break a turn

    # 2) Deterministic launch backstop (no model call) -> app_open, logged.
    #    The outcome is reported TRUTHFULLY: success, an honest "couldn't
    #    confirm", or a plain failure. A launch FAILURE is spoken as a failure
    #    (and trips the loop's ask-and-learn) — it is NOT handed to the model,
    #    which is where confident false successes get fabricated.
    try:
        target = router._launch_target(text)
        if target:
            special = _special_launch_tool(target)   # e.g. valorant -> launch_valorant
            if special:
                router.route(text)
                return honesty.run_tool_honestly(special).message
            if registry.get(_LAUNCH_TOOL) is not None:
                router.route(text)             # logs the launch decision (no model call)
                outcome = honesty.run_tool_honestly(_LAUNCH_TOOL, target)  # ungated
                if outcome.verdict == honesty.FAILURE:
                    # Honest failure stands (and trips ask-and-learn). OPTIONALLY
                    # add a gated "did you mean?" web suggestion — OFF by default,
                    # suggestion only, never launches (Task 4).
                    from dispatch import app_suggest
                    extra = app_suggest.maybe_suggest(target)
                    if extra:
                        return outcome.message + " " + extra
                return outcome.message
    except Exception:
        pass

    # 3) Decline to the existing brain; log the hand-off so the turn is captured.
    reply = fallback(text)
    try:
        dispatch_log.dispatch_log_append(
            dispatch_log.make_record(text, "agent-brain", model_id=MODEL_ID))
    except Exception:
        pass
    return reply
