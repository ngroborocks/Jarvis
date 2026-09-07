"""Public skill-cache API — the only surface brain/agent.py touches.

    lookup(utterance, ctx=None)          -> {"entry_id", "calls"} | None
    record(utterance, plan, verified=True, ctx=None) -> entry_id | None
    report_result(entry_id, ok: bool)    -> None
    verify_success(actions)              -> bool   (agent.py success gate)

Design guarantees (the honesty invariants):
  #1 record() no-ops unless verified=True (a real, chokepoint-confirmed success).
  #2 lookup() only PROPOSES calls; agent.py runs them through the same _execute +
     honesty path. The cache never dispatches or bypasses verification itself.
  #3 report_result(ok=False) decrements the streak; store quarantines on the 2nd
     consecutive failure.
  #4 every lookup/record/result logs a cache event (skillcache/log.py).

Everything is fail-soft: any internal error returns the safe value (None / no-op)
so the cache can never break a turn or fabricate a success.
"""
from __future__ import annotations

import json
from time import perf_counter

from . import adapt, config, embed, log, match, store

# ---- plan <-> execution-call shape --------------------------------------------
# stored plan:      [{"name": str, "args": dict}]
# execution call:   {"function": {"name": str, "arguments": dict}}  (agent loop)


def _plan_from_calls(calls) -> list[dict]:
    plan: list[dict] = []
    for c in calls or []:
        if isinstance(c, dict) and "function" in c:
            fn = c.get("function") or {}
            name, args = fn.get("name"), fn.get("arguments")
        else:
            name, args = (c or {}).get("name"), (c or {}).get("args")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except (json.JSONDecodeError, TypeError):
                args = {}
        plan.append({"name": str(name or "").strip(),
                     "args": args if isinstance(args, dict) else {}})
    return plan


def _calls_from_plan(plan: list[dict]) -> list[dict]:
    return [{"function": {"name": p["name"], "arguments": p.get("args") or {}}}
            for p in plan]


# ---- failure markers (mirror _execute's "(...)" convention + honesty declines) -
_FAIL_PREFIX = "("
_DECLINE_MARKERS = (
    "i didn't actually", "i can't", "i couldn't", "i don't have", "which site",
    "couldn't confirm", "couldn't verify", "could not confirm", "could not verify",
    "not available", "shall i try",
)


def verify_success(actions) -> bool:
    """Conservative real-success gate for a turn's tool-result strings.

    Requires >=1 action and NO failure/decline/unconfirmed marker. When unsure it
    returns False — we would rather not cache than cache a non-success (#1)."""
    if not actions:
        return False
    for a in actions:
        s = (a or "").strip()
        if not s or s.startswith(_FAIL_PREFIX):
            return False
        low = s.lower()
        if any(m in low for m in _DECLINE_MARKERS):
            return False
    return True


# ---- public API ---------------------------------------------------------------

def lookup(utterance: str, ctx=None):
    """Propose a verified plan for a repeated command, or None to reason normally."""
    if not config.enabled():
        return None
    t0 = perf_counter()
    try:
        conn = store.connect()
        res = match.match(conn, utterance)
        latency = (perf_counter() - t0) * 1000.0

        if res.decision == match.HIT and res.row is not None:
            cached_plan = json.loads(res.row["plan_json"])
            adapted = adapt.adapt(cached_plan, utterance)
            if adapted is None:
                log.event("cache_miss", utterance_norm=res.utterance_norm,
                          entry_id=res.entry_id, score=res.score,
                          latency_ms=latency, outcome="adapt_rejected")
                return None
            store.bump_hit(conn, res.entry_id)
            log.event("cache_hit", utterance_norm=res.utterance_norm,
                      entry_id=res.entry_id, score=res.score, latency_ms=latency)
            return {"entry_id": res.entry_id, "calls": _calls_from_plan(adapted)}

        kind = "cache_ask" if res.decision == match.ASK else "cache_miss"
        log.event(kind, utterance_norm=res.utterance_norm,
                  entry_id=res.entry_id, score=res.score, latency_ms=latency)
        return None
    except Exception as e:  # noqa: BLE001
        log.event("cache_miss", utterance_norm="", outcome=f"error:{type(e).__name__}")
        return None


def record(utterance: str, plan, verified: bool = True, ctx=None):
    """Store a plan ONLY for a chokepoint-verified real success (#1)."""
    if not verified:
        return None
    try:
        conn = store.connect()
        norm = match.normalize(utterance)
        stored_plan = _plan_from_calls(plan)
        if not stored_plan:
            return None
        vec = embed.embed(norm)
        blob = embed.to_blob(vec) if vec is not None else None
        ctx_json = json.dumps(ctx) if ctx else None
        entry_id = store.add(conn, utterance_norm=norm, embedding=blob,
                             plan_json=json.dumps(stored_plan), context=ctx_json)
        log.event("cache_record", utterance_norm=norm, entry_id=entry_id,
                  outcome="success")
        return entry_id
    except Exception:  # noqa: BLE001
        return None


def report_result(entry_id: int, ok: bool) -> None:
    """Feed a replay outcome back: extend/repair the streak, quarantine on 2 fails."""
    try:
        conn = store.connect()
        row = store.report(conn, entry_id, ok)
        quarantined = bool(row["quarantined"]) if row is not None else None
        log.event("cache_result", entry_id=entry_id,
                  outcome=("ok" if ok else "fail")
                  + (";quarantined" if quarantined else ""))
    except Exception:  # noqa: BLE001
        pass
