"""Per-day trigger budget for skill research (JARVIS_SKILLRESEARCH_DAILY_CAP).

A "trigger" is one full research attempt (up to MAX_SEARCHES web searches plus
one smart-lane call), counted whether or not it yields a usable plan — the cap
bounds SPEND, not success. The counter is a tiny JSON file in the vault
({"date": "YYYY-MM-DD", "count": n}) that resets implicitly when the date
rolls over. Fail-soft in the SAFE direction: if the file can't be read or
written, we refuse the trigger rather than allow unmetered spend.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import config

_APP_ROOT = Path(__file__).resolve().parent.parent


def _vault_dir() -> Path:
    """The vault dir, honoring a test-swapped memory.vault.VAULT_DIR."""
    try:
        from memory import vault
        return Path(vault.VAULT_DIR)
    except Exception:  # noqa: BLE001
        return _APP_ROOT / "vault"


def budget_file() -> Path:
    return _vault_dir() / "skillresearch_budget.json"


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.localtime())


def _load() -> dict:
    try:
        data = json.loads(budget_file().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        return {}
    except Exception:  # noqa: BLE001 — corrupt file: treat as unreadable
        raise
    return {}


def spent_today() -> int:
    try:
        data = _load()
    except Exception:  # noqa: BLE001
        return config.daily_cap()          # unreadable -> report exhausted
    return int(data.get("count", 0)) if data.get("date") == _today() else 0


def try_consume() -> bool:
    """Reserve one trigger. False when the daily cap is reached or on any
    bookkeeping error (never allow unmetered spend)."""
    try:
        cap = config.daily_cap()
        if cap <= 0:
            return False
        data = _load()
        count = int(data.get("count", 0)) if data.get("date") == _today() else 0
        if count >= cap:
            return False
        p = budget_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"date": _today(), "count": count + 1}),
                     encoding="utf-8")
        return True
    except Exception:  # noqa: BLE001
        return False
