"""Skill-research telemetry — vault/traces/skillresearch.jsonl (gitignored).

The spec wants the full research->plan->execution->verdict trace in the
existing trace stream tagged skill_research. Two writers deliver that:
  1. this file — one JSONL row per stage with the research-specific fields
     (queries, snippets, raw plan, rejection reason), joinable to the main
     turn trace by timestamp + utterance;
  2. hook.report() — appends the executed turn to dispatch/trace.py's
     smartlane.jsonl with lane="skill_research" (the existing stream), so the
     v5 distillation reader picks these turns up with zero changes.
Same split (and the same authorized-edit-scope reason) as skillcache/log.py.

Fail-soft: logging never raises into the turn.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

_APP_ROOT = Path(__file__).resolve().parent.parent

TAG = "skill_research"


def _traces_dir() -> Path:
    """vault/traces, honoring a test-swapped memory.vault.VAULT_DIR when present."""
    try:
        from memory import vault
        base = Path(vault.VAULT_DIR)
    except Exception:  # noqa: BLE001
        base = _APP_ROOT / "vault"
    return base / "traces"


def log_file() -> Path:
    return _traces_dir() / "skillresearch.jsonl"


def event(kind: str, *, utterance: str = "", detail: dict | None = None,
          outcome: str | None = None) -> None:
    """Append one research event. kind: sr_skip | sr_trigger | sr_research |
    sr_plan | sr_reject | sr_ask | sr_replay | sr_verdict. Never raises."""
    try:
        rec = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "tag": TAG,
            "kind": kind,
            "utterance": utterance[:300],
            "outcome": outcome,
        }
        if detail:
            rec["detail"] = detail
        p = log_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — telemetry must never break a turn
        pass
