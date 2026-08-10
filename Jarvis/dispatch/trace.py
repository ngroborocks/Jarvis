"""
Per-turn interaction trace -> vault/traces/smartlane.jsonl (gitignored).

DATA COLLECTION ONLY. One append-only JSONL record per turn (all lanes), capturing
enough to distil a per-skill specialist later: what was heard, which lane handled
it, the model, the REAL tool calls + results, the spoken reply, and an outcome
(success|partial|fail) derived from the actual tool results — NOT the wording of
the reply. No training/fine-tuning here; this only records.

Non-blocking: records are queued and flushed by a daemon thread so the voice loop
is never blocked on disk I/O. Fail-soft: any error is logged (loudly, not
swallowed) and never propagates into the turn.
"""

import json
import queue
import threading
from datetime import datetime, timezone
from pathlib import Path

from memory import vault


def trace_file() -> Path:
    """The gitignored trace file inside the vault (resolved live)."""
    return vault.VAULT_DIR / "traces" / "smartlane.jsonl"


def planner_file() -> Path:
    """The gitignored planner step-trace file inside the vault (resolved live).

    Separate from smartlane.jsonl because the planner records a different shape —
    one row per executed SUBGOAL step (see append_planner_step) — which seeds the
    future grounded-executor dataset. DATA ONLY; no training happens here."""
    return vault.VAULT_DIR / "traces" / "planner.jsonl"


_q: "queue.Queue" = queue.Queue(maxsize=2000)
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()


def _ensure_worker() -> None:
    global _worker
    if _worker is not None and _worker.is_alive():
        return
    with _worker_lock:
        if _worker is not None and _worker.is_alive():
            return
        _worker = threading.Thread(target=_drain, name="trace-writer", daemon=True)
        _worker.start()


def _drain() -> None:
    while True:
        path, rec = _q.get()                         # each item carries its dest
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception as e:                       # log loudly, never crash
            print(f"[trace] WARNING: write failed: {type(e).__name__}: {e}")
        finally:
            _q.task_done()


def _current_turn_id():
    """The decision-trace turn id, or None outside a traced turn.

    Imported lazily: dtrace imports this module (for enqueue), so a top-level
    import here would be circular. Fail-soft — a missing dtrace just means the
    join key is None, never a broken trace.
    """
    try:
        from dispatch import dtrace
        return dtrace.turn_id()
    except Exception:
        return None


def enqueue(path: Path, rec: dict) -> None:
    """Queue one record for `path` on the shared writer thread.

    Exposed so dispatch/dtrace.py can reuse this single daemon worker instead of
    starting a second one — the queue already carries its destination per item,
    so one thread serves every trace sink. Fail-soft like the rest of the module.
    """
    try:
        _ensure_worker()
        _q.put_nowait((path, rec))
    except queue.Full:
        print(f"[trace] WARNING: trace queue full — dropping a {path.name} record")
    except Exception as e:
        print(f"[trace] WARNING: {type(e).__name__}: {e}")


def outcome_of(tool_calls) -> str:
    """success|partial|fail from the REAL tool results (the ok flags), never the
    reply wording. A turn with no tool calls (pure chat/answer) counts as success."""
    calls = list(tool_calls or [])
    if not calls:
        return "success"
    oks = [bool(c.get("ok")) for c in calls]
    if all(oks):
        return "success"
    if any(oks):
        return "partial"
    return "fail"


def make_record(*, heard, lane, route_reason, model, tool_calls, spoken_reply) -> dict:
    tc = [{"name": c.get("name"), "args": c.get("args"),
           "real_result": c.get("real_result")} for c in (tool_calls or [])]
    return {
        "ts": datetime.now(timezone.utc).isoformat(),
        # Join key onto decisions.jsonl / planner.jsonl / dispatch_log (None
        # outside a traced turn). Additive: the rest of the record is unchanged.
        "turn_id": _current_turn_id(),
        "heard": heard,
        "lane": lane,
        "route_reason": route_reason,
        "model": model,
        "tool_calls": tc,
        "spoken_reply": spoken_reply,
        "outcome": outcome_of(tool_calls),
    }


def append_turn(*, heard, lane, route_reason, model, tool_calls, spoken_reply) -> None:
    """Build + enqueue one trace record. Cheap, non-blocking, never raises."""
    try:
        rec = make_record(heard=heard, lane=lane, route_reason=route_reason,
                          model=model, tool_calls=tool_calls,
                          spoken_reply=spoken_reply)
        _ensure_worker()
        _q.put_nowait((trace_file(), rec))
    except queue.Full:
        print("[trace] WARNING: trace queue full — dropping a record")
    except Exception as e:
        print(f"[trace] WARNING: {type(e).__name__}: {e}")


def make_planner_record(*, subgoal, screen_state_summary, action, real_result,
                        progressed) -> dict:
    """One planner step row: what subgoal we were on, what the screen ACTUALLY
    showed, the single action taken, the REAL result of that action (from the
    honesty gate), and whether the screen actually progressed. Honest by
    construction — every field is observed, none assumed."""
    return {
        "ts": datetime.now(timezone.utc).isoformat(),
        "turn_id": _current_turn_id(),          # join key (see make_record)
        "kind": "planner_step",
        "subgoal": subgoal,
        "screen_state_summary": screen_state_summary,
        "action": action,
        "real_result": real_result,
        "progressed": bool(progressed),
    }


def append_planner_step(*, subgoal, screen_state_summary, action, real_result,
                        progressed) -> None:
    """Build + enqueue one planner step record -> vault/traces/planner.jsonl.
    Cheap, non-blocking, never raises (mirrors append_turn)."""
    try:
        rec = make_planner_record(subgoal=subgoal,
                                  screen_state_summary=screen_state_summary,
                                  action=action, real_result=real_result,
                                  progressed=progressed)
        _ensure_worker()
        _q.put_nowait((planner_file(), rec))
    except queue.Full:
        print("[trace] WARNING: trace queue full — dropping a planner record")
    except Exception as e:
        print(f"[trace] WARNING: {type(e).__name__}: {e}")


def flush(timeout: float = 5.0) -> None:
    """Block until queued records are written (used by tests / clean shutdown)."""
    try:
        _q.join()
    except Exception:
        pass
