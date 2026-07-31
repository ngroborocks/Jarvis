"""Web research for an unknown request — 1-2 queries via the EXISTING gated
web search (tools/websearch.py through registry.run(allow_gated=True)).

SAFETY (load-bearing): everything that comes back is UNTRUSTED DATA. Snippets
are never executed, never treated as instructions, and never shown to the
local model — only the smart-lane planner sees them (plan.py wraps them in an
explicit do-not-follow-instructions frame), and its output is then schema-
validated against the real tool registry. Research text cannot add a tool,
cannot skip a confirm gate, cannot change what executes.

Query formulation is DETERMINISTIC (no model call): the cleaned utterance
itself, plus a "how to …" variant. That keeps the per-trigger spend bounded
and the behavior testable.
"""
from __future__ import annotations

import re

from . import config

_WAKE_PREFIX = re.compile(r"^(hey|ok|okay|hi|yo)?[,\s]*jarvis[,!.]?\s*", re.I)
_POLITE_PREFIX = re.compile(
    r"^(?:please\s+|can you\s+|could you\s+|would you\s+|will you\s+)+", re.I)


def clean(utterance: str) -> str:
    """Strip wake word + politeness wrappers; collapse whitespace."""
    t = _WAKE_PREFIX.sub("", (utterance or "").strip())
    t = _POLITE_PREFIX.sub("", t.strip())
    return " ".join(t.split()).strip(" ?!.")


def queries(utterance: str) -> list[str]:
    """1-2 deterministic search queries for the utterance (capped MAX_SEARCHES)."""
    base = clean(utterance)
    if not base:
        return []
    out = [base]
    if not base.lower().startswith("how to"):
        out.append(f"how to {base} on Windows")
    return out[: config.MAX_SEARCHES]


def gather(utterance: str) -> list[dict]:
    """Run the gated web search for each query; collect snippet DATA.

    Returns [{"query": q, "snippet": s}, ...] — failed/empty searches are
    simply omitted (fail-soft; the planner may still succeed on one snippet,
    and zero snippets is a valid "plan from the request alone" input).
    """
    from tools import registry
    out: list[dict] = []
    for q in queries(utterance):
        try:
            snippet = str(registry.run("web_search", q, allow_gated=True) or "")
        except Exception:  # noqa: BLE001 — one dead provider must not kill the attempt
            continue
        snippet = snippet.strip()
        if snippet:
            out.append({"query": q, "snippet": snippet[:600]})
    return out
