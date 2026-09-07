"""Public skill-research API — the only surface brain/agent.py touches.

    attempt(utterance, ctx=None) -> {"ask": question}
                                  | {"calls": [...], "ctx": {...}}
                                  | None
    report(utterance, sr_ctx, ok=..., calls=..., actions=...) -> None

TRIGGER (narrow, deterministic — all must hold, checked in this order):
  - JARVIS_SKILLRESEARCH on (agent.py additionally requires JARVIS_SKILLCACHE);
  - the skill cache already MISSED (attempt is only reached from that branch);
  - the request is an ACTIONABLE task, not chat/a question (clean imperative
    after politeness-stripping);
  - it is NOT clarify-worthy (vague anaphora never triggers — clarify wins);
  - NO direct tool match (the local lane's existing vocabulary would cover it);
  - the per-day trigger budget (JARVIS_SKILLRESEARCH_DAILY_CAP) has room.

TWO-TURN FLOW (summarize BEFORE executing, spec's voice UX):
  Turn 1: research (<=2 gated searches) + one smart-lane plan call. A valid
  plan is NOT executed — it is staged behind the EXISTING confirm gate
  (tools/confirm.py) and attempt returns {"ask": "...my plan: ... — shall I
  proceed, sir?"} which agent.py speaks verbatim. Nothing has run.
  Turn 2: Neil's "yes" fires the staged callback, which ARMS the pending plan
  and re-enters brain.agent.respond(same utterance); this time attempt returns
  {"calls": ...} and agent.py runs them through the SAME replay path a
  skill-cache hit uses — per-step _execute (registry gates + per-step confirm
  for destructive tools), honesty chokepoint, verify, and record-on-success
  with ctx {"source": "research", "query": ...}. No new execution path exists.

Fail-soft everywhere: any internal error returns None so research can never
break a turn, and research text is DATA only (see research.py / plan.py).
"""
from __future__ import annotations

import re
import time

from . import budget, config, log, plan, research

# ---- trigger gating -----------------------------------------------------------

# A question is an ANSWER task, not an action — never research-triggered.
_QUESTION_OPENERS = (
    "what", "whats", "who", "whos", "when", "where", "why", "how", "which",
    "is", "are", "was", "were", "am", "do", "does", "did", "should", "tell",
    "explain", "describe")

# Clarify-worthy vagueness: unresolved references the planner could only guess
# at. Clarify wins — these NEVER trigger research.
_VAGUE_RE = re.compile(
    r"\b(that thing|the thing|this thing|that stuff|the stuff|that one|"
    r"the one from|from (earlier|before|yesterday)|you know (what|the)|"
    r"sort (that|it|this) out|handle (that|it|this)|deal with (that|it|this)|"
    r"fix (that|it|this)\b(?!\s+\w))\b", re.I)

# Vocabulary the EXISTING local lane already covers (keyword lane + _SAFE_TOOLS
# domains). A hit here means "direct tool match" — the local model handles it,
# research must not fire. Deliberately broad: false skip = cheap (normal turn),
# false trigger = spend.
_COVERED_RE = re.compile(
    r"\b(open|close|launch|minimi[sz]e|maximi[sz]e|restore|focus|switch|"
    r"window|tab|browser|screenshot|screen|click|scroll|note|task|todo|"
    r"remind|reminder|journal|flashcard|contact|file|folder|document|"
    r"search|find|look up|google|read|summari[sz]e|calculate|math|"
    r"stream|obs|record|clipboard|paste|copy|brief|briefing|vault|remember|"
    r"recall|weather|news|play|pause|music|volume|gpu|cpu|memory|process|"
    r"stats|status|ip|network)\b", re.I)


def _skip_reason(cleaned: str) -> str | None:
    """Why this utterance must NOT trigger research (None = may trigger)."""
    words = cleaned.lower().split()
    if len(words) < 2:
        return "too_short"
    if _VAGUE_RE.search(cleaned):
        return "clarify_worthy"
    if words[0].rstrip("'s") in _QUESTION_OPENERS or words[0] in _QUESTION_OPENERS:
        return "question_not_action"
    if _COVERED_RE.search(cleaned):
        return "direct_tool_match"
    return None


# ---- pending (announced, awaiting confirmation) plan --------------------------

_PENDING: dict | None = None    # {"utterance","calls","ctx","steps","t0","armed"}


def _take_pending(utterance: str) -> dict | None:
    """Consume the ARMED pending plan iff it matches this exact utterance."""
    global _PENDING
    p = _PENDING
    if p is None:
        return None
    if time.time() - p["t0"] > config.PENDING_TTL_S:
        _PENDING = None
        return None
    if not p["armed"] or p["utterance"] != utterance:
        return None
    _PENDING = None
    return p


def _confirmed() -> str:
    """Confirm-gate callback: arm the pending plan and re-enter the agent so
    the plan replays through the normal dispatch path (no new execution path)."""
    global _PENDING
    p = _PENDING
    if p is None or time.time() - p["t0"] > config.PENDING_TTL_S:
        _PENDING = None
        return "That plan has expired, sir — ask me again and I'll redo it."
    p["armed"] = True
    from brain import agent
    return agent.respond(p["utterance"])


def _summary(steps: list[dict]) -> str:
    parts = []
    for s in steps:
        arg = next(iter(s["args"].values()), "")
        parts.append((s["name"].replace("_", " ") + (f" {arg}" if arg else "")))
    return ", then ".join(parts)


def _hud(msg: str) -> None:
    try:
        from ui import state_bus
        state_bus.event(msg[:60])
    except Exception:  # noqa: BLE001
        pass


# ---- public API ---------------------------------------------------------------

def attempt(utterance: str, ctx=None, force: bool = False):
    """See module docstring. Never raises; None = fall through to the model.

    force=True (teach mode, skillresearch.teach) skips the covered/question
    short-circuits — the user explicitly asked to learn this — but never the
    too-short guard or the daily budget."""
    try:
        if not config.enabled():
            return None
        pending = _take_pending(utterance)
        if pending is not None:
            log.event("sr_replay", utterance=utterance,
                      detail={"query": pending["ctx"].get("query")})
            _hud("skill-research: executing confirmed plan")
            return {"calls": pending["calls"], "ctx": pending["ctx"]}

        cleaned = research.clean(utterance)
        reason = _skip_reason(cleaned)
        if force and reason in ("clarify_worthy", "question_not_action", "direct_tool_match"):
            reason = None
        if reason:
            log.event("sr_skip", utterance=utterance, outcome=reason)
            return None
        if not budget.try_consume():
            log.event("sr_skip", utterance=utterance, outcome="daily_cap")
            return None

        log.event("sr_trigger", utterance=utterance)
        _hud("skill-research: looking it up")
        snippets = research.gather(utterance)
        log.event("sr_research", utterance=utterance,
                  detail={"queries": research.queries(utterance),
                          "hits": len(snippets)})

        from brain import agent as _agent      # already imported (we run inside it)
        steps = plan.make_plan(cleaned, snippets,
                               _agent._SAFE_TOOLS, _agent._ARG_NAME)
        if not steps:
            log.event("sr_reject", utterance=utterance, outcome="no_valid_plan")
            # TOOL GAP (log only): the cache missed AND the schema-validated
            # planner found no registered tool that plausibly covers this.
            # A human reviews vault/traces/tool_gaps.jsonl; nothing is generated.
            try:
                from skillresearch import toolgap as _toolgap
                _toolgap.log_gap(utterance, reason="no_valid_plan",
                                 ctx={"source": (ctx or {}).get("source", "research"),
                                      "snippets": len(snippets)})
            except Exception:
                pass
            return None

        sr_ctx = {"source": (ctx or {}).get("source", "research"),
                  "query": snippets[0]["query"] if snippets else cleaned}
        calls = [{"function": {"name": s["name"], "arguments": dict(s["args"])}}
                 for s in steps]
        global _PENDING
        _PENDING = {"utterance": utterance, "calls": calls, "ctx": sr_ctx,
                    "steps": steps, "t0": time.time(), "armed": False}
        from tools import confirm
        question = confirm.stage(
            "I didn't know how to do that, sir, so I looked it up. "
            f"My plan: {_summary(steps)}", _confirmed)
        log.event("sr_ask", utterance=utterance, detail={"plan": steps})
        return {"ask": question}
    except Exception as e:  # noqa: BLE001 — research can never break a turn
        print(f"[skillresearch] attempt failed: {type(e).__name__}: {e}")
        return None


def _action_ok(action: str) -> bool:
    return bool((action or "").strip()) and not action.strip().startswith("(")


def report(utterance: str, sr_ctx: dict, *, ok: bool,
           calls=None, actions=None) -> None:
    """Record the execution verdict of a researched plan: one sr_verdict row in
    the research log AND one lane="skill_research" turn in the EXISTING trace
    stream (dispatch/trace.py) — future training data. Never raises."""
    try:
        log.event("sr_verdict", utterance=utterance,
                  detail={"query": (sr_ctx or {}).get("query")},
                  outcome="success" if ok else "fail")
        from dispatch import trace
        tc = []
        for c, a in zip(calls or [], actions or []):
            fn = (c or {}).get("function") or {}
            tc.append({"name": fn.get("name"), "args": fn.get("arguments"),
                       "real_result": str(a)[:600], "ok": _action_ok(str(a))})
        trace.append_turn(heard=utterance, lane="skill_research",
                          route_reason="researched plan (skill_research)",
                          model="smart_lane_plan+local_replay",
                          tool_calls=tc, spoken_reply="")
    except Exception:  # noqa: BLE001
        pass
