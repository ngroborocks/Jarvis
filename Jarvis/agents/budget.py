"""
Budget cap for Claude dispatch (Phase 2 — CLAUDE.md: "budget cap so a runaway
job can't rack up cost").

Tracks cumulative USD spend in a small JSON ledger and refuses new dispatches
once the daily cap (JARVIS_BUDGET_USD) is reached. The ledger resets each day.
This is a safety brake, not an accountant — Claude Code reports total_cost_usd
per run (via `--output-format json`) and we sum it.

The cap is checked BEFORE a job is dispatched and the cost is recorded AFTER it
finishes, so a single job can still overshoot the cap by its own cost; the cap
then blocks the *next* one. Tighten with CLAUDE_MAX_TURNS for a per-job bound.
"""

import json
import os
import threading
from datetime import date

from agents import config
from state import _CODE_DIR

# Runtime ledger; gitignored alongside journal.md. Anchored to the code dir (not
# CWD) so the daily ledger is consistent regardless of where Jarvis was launched.
LEDGER = os.path.join(_CODE_DIR, "agents_budget.json")
_lock = threading.Lock()


def _today() -> str:
    return date.today().isoformat()


def _load() -> dict:
    """Load today's ledger, resetting if the stored date is stale or missing."""
    if not os.path.exists(LEDGER):
        return {"date": _today(), "spent": 0.0}
    try:
        with open(LEDGER, encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"date": _today(), "spent": 0.0}
    if data.get("date") != _today():
        return {"date": _today(), "spent": 0.0}
    return {"date": _today(), "spent": float(data.get("spent", 0.0))}


def _save(data: dict) -> None:
    # Write-and-replace so a crash mid-write can't leave a truncated ledger that
    # _load() would treat as corrupt and silently reset to spent=0 (fail-OPEN,
    # wiping the day's recorded budget). os.replace is atomic on the same volume.
    tmp = f"{LEDGER}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, LEDGER)


def spent_today() -> float:
    with _lock:
        return _load()["spent"]


def remaining() -> float:
    return max(0.0, config.BUDGET_USD - spent_today())


def can_dispatch() -> bool:
    """True if today's spend is still under the cap."""
    return remaining() > 0.0


def record(cost_usd: float) -> float:
    """Add a completed job's cost to today's ledger; return the new total."""
    with _lock:
        data = _load()
        data["spent"] = round(data["spent"] + max(0.0, cost_usd), 6)
        _save(data)
        return data["spent"]
