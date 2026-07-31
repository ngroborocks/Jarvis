"""Skill-research configuration (env-driven, mirrors skillcache/config.py).

The master switch JARVIS_SKILLRESEARCH is also read in brain/agent.py to gate
the hook-site extension; this module is the single source for the rest of
skillresearch. Skill research DEPENDS on the skill cache (verified plans are
stored there), so agent.py only consults it when JARVIS_SKILLCACHE is also on.
"""
from __future__ import annotations

import os

_TRUE = ("1", "on", "true", "yes")

# Per-trigger budget (spec): at most 2 web searches + 1 smart-lane call.
MAX_SEARCHES = 2
MAX_SMART_CALLS = 1
# A researched plan is short by construction — a long one is a planning smell.
MAX_STEPS = 4
# Staged (announced, awaiting "yes") plans expire after this many seconds.
PENDING_TTL_S = 60.0


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in _TRUE


def enabled() -> bool:
    """Master switch. Default OFF."""
    return _flag("JARVIS_SKILLRESEARCH", "0")


def daily_cap() -> int:
    """Max research TRIGGERS per day (searches+plan calls are per-trigger capped)."""
    try:
        return max(0, int(os.getenv("JARVIS_SKILLRESEARCH_DAILY_CAP", "20")))
    except ValueError:
        return 20
