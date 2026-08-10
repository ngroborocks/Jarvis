"""
Structured dispatch log (Task 3) — the point of this branch.

Every routing decision is appended as one JSON record so the corpus becomes
future training data. It lives in the VAULT but is SEPARATE from the journal
skill (it is NOT routed through journal.md / brain.llm) and is GITIGNORED
(`vault/dispatch_log/` is in .gitignore) because it grows unbounded and is
local-only.

Per-record schema (exactly these keys):
    timestamp, raw_request, chosen_skill, confidence, alternatives_considered,
    tool_calls_made, outcome_placeholder, model_id

- Append-only: records are only ever added (open mode "a"); nothing here edits or
  deletes an existing record.
- Local only, no network. The append tool does pure file I/O — it NEVER calls
  registry.run and so can never reach a gated action.
- No PII beyond the request text itself (`raw_request`); no user identity is
  stored.

`dispatch_log_append` is registered as a LOCAL, ungated tool. It is added to the
dispatcher's safe allowlist in dispatch/safe_tools.py (NOT to brain/agent's
_SAFE_TOOLS tuple, which is in a protected file).
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from memory import vault
from tools import registry

# Exact record schema (order is the documented schema order).
# `turn_id` was appended (never inserted) so existing readers that index by
# position are unaffected; it is the join key onto decisions.jsonl /
# smartlane.jsonl / planner.jsonl. Timestamps could never serve as that key
# because _unique_now() below hands out strictly-increasing SYNTHETIC stamps
# that do not match any other sink's wall clock.
SCHEMA = (
    "timestamp", "raw_request", "chosen_skill", "confidence",
    "alternatives_considered", "tool_calls_made", "outcome_placeholder",
    "model_id", "turn_id",
)

# Sentinel for a not-yet-labelled outcome (later correct/incorrect labelling).
OUTCOME_UNLABELLED = "unlabeled"

# Timestamps double as record IDs for miss-flag corrections, so they MUST be
# unique — two rapid make_record() calls otherwise collide (the clock may not
# tick between them) and a single miss-flag would mark the wrong record. Hand out
# strictly-increasing UTC timestamps within the process.
_ts_lock = threading.Lock()
_last_ts: datetime | None = None


def _unique_now() -> str:
    global _last_ts
    with _ts_lock:
        ts = datetime.now(timezone.utc)
        if _last_ts is not None and ts <= _last_ts:
            ts = _last_ts + timedelta(microseconds=1)
        _last_ts = ts
        return ts.isoformat()


def log_dir() -> Path:
    """The gitignored dispatch-log folder inside the vault (resolved live)."""
    return vault.VAULT_DIR / "dispatch_log"


def _log_file() -> Path:
    """Monthly shard so a single file never grows without bound."""
    return log_dir() / f"{datetime.now():%Y-%m}.jsonl"


def make_record(raw_request: str, chosen_skill: str, *,
                confidence=None, alternatives_considered=None,
                tool_calls_made=None, outcome_placeholder=OUTCOME_UNLABELLED,
                model_id: str | None = None) -> dict:
    """Build a well-formed record. `confidence` may be a float or a placeholder
    string when the design exposes no score; the key is always present."""
    if model_id is None:
        # Default provenance from the resolved main-brain config.
        try:
            from dispatch.model_config import MODEL_ID
            model_id = MODEL_ID
        except Exception:
            model_id = "unknown"
    turn_id = None
    try:                                          # lazy: dtrace is optional
        from dispatch import dtrace
        turn_id = dtrace.turn_id()
    except Exception:
        pass
    return {
        "timestamp": _unique_now(),               # unique -> safe miss-flag ID
        "raw_request": str(raw_request or ""),
        "chosen_skill": str(chosen_skill or ""),
        "confidence": confidence,
        "alternatives_considered": list(alternatives_considered or []),
        "tool_calls_made": list(tool_calls_made or []),
        "outcome_placeholder": outcome_placeholder,
        "model_id": str(model_id),
        "turn_id": turn_id,
    }


def _normalise(record) -> dict:
    """Accept a dict or a JSON string; coerce to the exact schema (extra keys
    dropped, missing keys filled) so every line on disk is uniform."""
    if isinstance(record, str):
        try:
            record = json.loads(record)
        except json.JSONDecodeError as e:
            raise registry.ToolError(f"dispatch_log record isn't valid JSON: {e}") from e
    if not isinstance(record, dict):
        raise registry.ToolError("dispatch_log record must be an object")
    base = make_record(record.get("raw_request", ""),
                       record.get("chosen_skill", ""))
    base.update({k: record[k] for k in SCHEMA if k in record})
    # Never trust a caller-supplied timestamp/model gap — keep the schema exact.
    base["alternatives_considered"] = list(base.get("alternatives_considered") or [])
    base["tool_calls_made"] = list(base.get("tool_calls_made") or [])
    return base


def dispatch_log_append(record) -> str:
    """LOCAL, append-only. Append one routing record to the vault dispatch log.

    Pure file I/O — never calls another tool, so it can never reach a gated
    action. Returns a short confirmation. Any failure is an explicit message,
    never a silent drop or an uncaught traceback.
    """
    rec = _normalise(record)
    try:
        log_dir().mkdir(parents=True, exist_ok=True)
        with _log_file().open("a", encoding="utf-8") as f:      # append-only
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError as e:
        raise registry.ToolError(f"couldn't write the dispatch log: {e}") from e
    return "dispatch record logged"


def read_records(limit: int | None = None, apply_labels: bool = True) -> list[dict]:
    """Read records across the date shards (newest last). For inspection/tests.

    The main log is append-only and never mutated; miss-flag corrections live in
    a sibling `corrections.jsonl`. With apply_labels=True the latest correction
    for a record is overlaid onto its `outcome_placeholder`, so a flagged entry
    reads back as 'incorrect' without ever rewriting the log."""
    out: list[dict] = []
    d = log_dir()
    if not d.exists():
        return out
    for shard in sorted(d.glob("[0-9]*.jsonl")):          # date shards only
        for line in shard.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    if apply_labels:
        labels = _read_corrections()
        for rec in out:
            ts = rec.get("timestamp")
            if ts in labels:
                rec["outcome_placeholder"] = labels[ts]
    return out[-limit:] if limit else out


# --- miss-flagging (Task 4): mark the most recent decision incorrect ----------
OUTCOME_INCORRECT = "incorrect"

# Trigger phrases the live input path can match to flag the last decision in the
# moment (e.g. spoken "that was wrong"). No new Supervisor logic — this is a
# matcher the EXISTING keyword fast-path / an F-key handler can call.
_MISS_FLAG_PHRASES = (
    "that was wrong", "that's wrong", "thats wrong", "that was incorrect",
    "that is wrong", "you got that wrong", "that's not right", "thats not right",
    "wrong jarvis", "mark that wrong", "flag that", "that was a miss",
    "wrong answer", "that was the wrong",
)
_WAKE_STRIP = re.compile(r"^(?:hey |ok |okay )?jarvis[,!.\s]*", re.I)


def is_miss_flag(text: str) -> bool:
    """True if `text` is a 'that was wrong' correction trigger."""
    t = _WAKE_STRIP.sub("", (text or "").strip().lower()).rstrip(".!? ")
    return any(p in t for p in _MISS_FLAG_PHRASES)


def corrections_file() -> Path:
    return log_dir() / "corrections.jsonl"


def _read_corrections() -> dict:
    """Map target_timestamp -> latest outcome label (last write wins)."""
    f = corrections_file()
    labels: dict = {}
    if not f.exists():
        return labels
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            c = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = c.get("target_timestamp")
        if ts:
            labels[ts] = c.get("outcome", OUTCOME_INCORRECT)
    return labels


def flag_last(reason: str | None = None) -> str:
    """LOCAL, append-only. Mark the MOST RECENT dispatch decision as incorrect by
    appending a correction record (the main log is never rewritten). Pure file
    I/O — never calls another tool, so it can never reach a gated action."""
    recs = read_records(apply_labels=False)
    if not recs:
        return "There's no recent decision to flag, sir."
    last = recs[-1]
    correction = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "target_timestamp": last.get("timestamp"),
        "target_request": last.get("raw_request", ""),
        "outcome": OUTCOME_INCORRECT,
        "reason": str(reason or ""),
    }
    try:
        log_dir().mkdir(parents=True, exist_ok=True)
        with corrections_file().open("a", encoding="utf-8") as f:   # append-only
            f.write(json.dumps(correction, ensure_ascii=False) + "\n")
    except OSError as e:
        raise registry.ToolError(f"couldn't write the correction: {e}") from e
    req = (last.get("raw_request") or "").strip()
    tail = f" — '{req[:60]}'" if req else ""
    return f"Noted, sir — I've flagged my last decision as wrong{tail}."


# LOCAL, ungated, append-only. NOT a gated tool; never targets a gated action.
registry.register("dispatch_log_flag_last", flag_last,
                  description="Mark the most recent dispatch decision as incorrect "
                              "(local, append-only correction).")
registry.register("dispatch_log_append", dispatch_log_append,
                  description="Append a structured routing record to the "
                              "gitignored vault dispatch log (local, append-only).")
