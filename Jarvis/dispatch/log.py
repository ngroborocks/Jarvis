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
from datetime import datetime, timezone
from pathlib import Path

from memory import vault
from tools import registry

# Exact record schema (order is the documented schema order).
SCHEMA = (
    "timestamp", "raw_request", "chosen_skill", "confidence",
    "alternatives_considered", "tool_calls_made", "outcome_placeholder",
    "model_id",
)

# Sentinel for a not-yet-labelled outcome (later correct/incorrect labelling).
OUTCOME_UNLABELLED = "unlabeled"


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
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "raw_request": str(raw_request or ""),
        "chosen_skill": str(chosen_skill or ""),
        "confidence": confidence,
        "alternatives_considered": list(alternatives_considered or []),
        "tool_calls_made": list(tool_calls_made or []),
        "outcome_placeholder": outcome_placeholder,
        "model_id": str(model_id),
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


def read_records(limit: int | None = None) -> list[dict]:
    """Read back records across shards (newest last). For inspection/tests."""
    out: list[dict] = []
    d = log_dir()
    if not d.exists():
        return out
    for shard in sorted(d.glob("*.jsonl")):
        for line in shard.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return out[-limit:] if limit else out


# LOCAL, ungated, append-only. NOT a gated tool; never targets a gated action.
registry.register("dispatch_log_append", dispatch_log_append,
                  description="Append a structured routing record to the "
                              "gitignored vault dispatch log (local, append-only).")
