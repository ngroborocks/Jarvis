"""
Persistence for routines (Phase 3A).

Routines live in routines.json, anchored to the code dir (like the journal and
budget ledger) so they don't move with the working directory. This file is
deliberately separate from working memory: a FORGET clears the conversation but
NEVER touches routines (CLAUDE.md — routines/skills persist across FORGET).

Schema (routines.json):
    {
      "<name>": {
        "trigger": "<phrase that fires it, lower-case substring match>",
        "actions": [ {"tool": "<registered tool name>", "args": {...}}, ... ]
      },
      ...
    }
"""

import json
import os
import threading

from state import _CODE_DIR

ROUTINES_FILE = os.path.join(_CODE_DIR, "routines.json")
_lock = threading.Lock()


def load() -> dict:
    """Return all routines (empty dict if none / unreadable)."""
    with _lock:
        if not os.path.exists(ROUTINES_FILE):
            return {}
        try:
            with open(ROUTINES_FILE, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            return {}


def save(routines: dict) -> None:
    with _lock:
        with open(ROUTINES_FILE, "w", encoding="utf-8") as f:
            json.dump(routines, f, indent=2)


def upsert(name: str, trigger: str, actions: list[dict]) -> None:
    """Create or replace a routine."""
    routines = load()
    routines[name.lower()] = {"trigger": trigger.lower().strip(),
                              "actions": actions}
    save(routines)


def add_action(name: str, action: dict) -> bool:
    """Append an action to an existing routine. Returns False if it doesn't exist."""
    routines = load()
    r = routines.get(name.lower())
    if r is None:
        return False
    r.setdefault("actions", []).append(action)
    save(routines)
    return True


def remove(name: str) -> bool:
    routines = load()
    if name.lower() in routines:
        del routines[name.lower()]
        save(routines)
        return True
    return False


# Default routines seeded on first run so the Phase 3C chain works out of the box.
# Only added if a routine of that name doesn't already exist — user edits win.
_DEFAULTS = {
    "stream": {
        "trigger": "start my stream",
        "actions": [{"tool": "start_stream", "args": {}}],
    },
    "valorant": {
        "trigger": "launch valorant",
        "actions": [
            {"tool": "launch_valorant", "args": {}},
            {"tool": "open_twitch_chat", "args": {}},
        ],
    },
}


def seed_defaults() -> list[str]:
    """Add any missing default routines. Returns the names actually added."""
    routines = load()
    added = []
    for name, spec in _DEFAULTS.items():
        if name not in routines:
            routines[name] = spec
            added.append(name)
    if added:
        save(routines)
    return added
