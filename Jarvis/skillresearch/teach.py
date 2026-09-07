"""Explicit "teach it" mode — on-demand skill research (v6 direction).

A voice/command trigger ("learn how to <goal>", "teach yourself to <goal>",
"figure out how to <goal>") invokes skill-research's plan -> confirm -> execute
-> verify -> cache loop NOW, instead of only lazily on a cache miss. Verified
runs write straight to the skill cache through the existing hook-site path.

Flag: JARVIS_TEACH_MODE, default OFF. With it off `parse()` and `handle()`
return None and nothing is imported, so behaviour is byte-identical.
It also requires JARVIS_SKILLCACHE and JARVIS_SKILLRESEARCH to be on
(the research loop stores verified plans in the cache).

This module is NOT wired into the live turn loop: the call site would be in
brain/agent.py (a protected file). The exact change needed is documented in
the dispatch report and SKILLRESEARCH_REPORT.md; `handle()` returns the same
dict shape as skillresearch.hook.attempt() so the hook site can treat it
identically ({"ask": question} to stage, or {"calls", "ctx"} on the confirmed
re-entry).

This is the in-house replacement for the rejected Hermes Agent skill loop.
"""
from __future__ import annotations

import os
import re

_TRUE = ("1", "on", "true", "yes")
_TEACH_RE = re.compile(
    r"^\s*(?:(?:hey|ok|okay)?[\s,]*jarvis[\s,]*)?"
    r"(?:(?:please|could you|can you)\s+)?"
    r"(?:learn how to|teach yourself (?:how )?to|figure out how to|work out how to)"
    r"\s+(?P<goal>.+?)[\s.!?]*$", re.I)


def enabled() -> bool:
    return os.getenv("JARVIS_TEACH_MODE", "0").strip().lower() in _TRUE


def parse(text: str) -> str | None:
    """Return the goal phrase if `text` is a teach request and the flag is on."""
    if not enabled() or not text:
        return None
    m = _TEACH_RE.match(text)
    if not m:
        return None
    goal = m.group("goal").strip()
    return goal if len(goal.split()) >= 2 else None


def handle(text: str, *, attempt=None) -> dict | None:
    """Run the on-demand research loop for a teach request.

    Returns None when this is not a teach request (or the flag is off), else
    whatever skill-research's attempt() returns for the goal with
    force=True (skip the "already covered by a direct tool" short-circuit —
    the user explicitly asked to learn it) and ctx source "teach".
    `attempt` is injectable for tests."""
    goal = parse(text)
    if goal is None:
        return None
    try:
        if attempt is None:
            from skillresearch import hook as _hook
            attempt = _hook.attempt
        return attempt(goal, ctx={"source": "teach", "trigger": text}, force=True)
    except TypeError:
        # An older attempt() without `force`: fall back to the plain call.
        return attempt(goal, ctx={"source": "teach", "trigger": text})
    except Exception as e:  # noqa: BLE001 — teach mode can never break a turn
        print(f"[teach] failed: {type(e).__name__}: {e}")
        return None
