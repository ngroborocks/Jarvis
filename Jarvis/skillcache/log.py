"""Cache-event telemetry — the future v5 training signal.

Honesty invariant #4 wants cache_hit/cache_miss + entry_id + latency logged with
the turn telemetry. The authorized-edits scope for this task keeps new code under
skillcache/ (no edit to dispatch/trace.py), so cache events are written to their
own JSONL stream, `vault/traces/skillcache.jsonl`, joinable to the main turn
trace by timestamp + utterance. Folding these fields into dispatch/trace's
`make_record` is a deferred 2-line change (see SKILLCACHE_REPORT.md).

Fail-soft: logging never raises into the turn.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

_APP_ROOT = Path(__file__).resolve().parent.parent


def _traces_dir() -> Path:
    """vault/traces, honoring a test-swapped memory.vault.VAULT_DIR when present."""
    try:
        from memory import vault
        base = Path(vault.VAULT_DIR)
    except Exception:  # noqa: BLE001
        base = _APP_ROOT / "vault"
    return base / "traces"


def log_file() -> Path:
    return _traces_dir() / "skillcache.jsonl"


def event(kind: str, *, utterance_norm: str = "", entry_id: int | None = None,
          score: float | None = None, latency_ms: float | None = None,
          outcome: str | None = None) -> None:
    """Append one cache event. kind: cache_hit | cache_miss | cache_ask |
    cache_record | cache_result. Never raises."""
    try:
        rec = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "kind": kind,
            "utterance_norm": utterance_norm,
            "entry_id": entry_id,
            "score": round(score, 4) if isinstance(score, (int, float)) else None,
            "latency_ms": round(latency_ms, 2) if isinstance(latency_ms, (int, float)) else None,
            "outcome": outcome,
        }
        p = log_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except Exception:  # noqa: BLE001 — telemetry must never break a turn
        pass
