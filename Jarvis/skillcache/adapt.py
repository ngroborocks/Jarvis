"""Constrained argument adaptation for a cache hit.

Given a cached plan (the exact tool calls that ran) and a NEW utterance, ask a
small local model (Ollama qwen3:8b) to adapt only the ARGUMENT VALUES to the new
utterance — never adding, removing, renaming, or reordering tool calls.

Hard validation (honesty-preserving): the adapted plan must have the identical
sequence of tool names as the cached plan, and every name must be a real
registered tool. Any drift, malformed output, or model error -> return None, and
the caller falls through to the normal reasoning path. The cache never invents
tools.

Plan shape (in and out): a list of {"name": str, "args": dict}.
"""
from __future__ import annotations

import json

from . import config

_SYS = (
    "You adapt the ARGUMENTS of a fixed tool plan to a new user request. "
    "You are given a JSON list of tool calls that previously worked, and a new "
    "request. Return a JSON list with the EXACT SAME tool names in the EXACT "
    "SAME order and count — change ONLY argument values so they fit the new "
    "request. Never add, remove, rename, or reorder tools. Never invent a tool. "
    'Respond with ONLY a JSON object {"calls": [{"name": ..., "args": {...}}, ...]} '
    "and nothing else."
)


def _names(plan: list[dict]) -> list[str]:
    return [str((c or {}).get("name", "")).strip().lower() for c in plan]


def _registered_names() -> set[str]:
    """Valid tool names, or empty set if the registry can't be imported."""
    try:
        from tools import registry
        return {n.lower() for n in registry.names()}
    except Exception:  # noqa: BLE001
        return set()


def _parse(content: str) -> list[dict] | None:
    try:
        obj = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return None
    calls = obj.get("calls") if isinstance(obj, dict) else obj
    if not isinstance(calls, list):
        return None
    out: list[dict] = []
    for c in calls:
        if not isinstance(c, dict) or "name" not in c:
            return None
        out.append({"name": str(c["name"]).strip(),
                    "args": c.get("args") if isinstance(c.get("args"), dict) else {}})
    return out


def validate(cached_plan: list[dict], adapted: list[dict] | None) -> bool:
    """True iff `adapted` keeps the cached tool-name sequence and all names are real."""
    if not adapted or len(adapted) != len(cached_plan):
        return False
    if _names(adapted) != _names(cached_plan):
        return False
    registered = _registered_names()
    if registered and not all(n in registered for n in _names(adapted)):
        return False
    return True


def adapt(cached_plan: list[dict], utterance: str,
          *, chat_fn=None) -> list[dict] | None:
    """Adapt cached_plan's args to `utterance`. Returns a validated plan or None.

    `chat_fn(model, messages)` is injectable for tests; defaults to ollama.chat.
    """
    if not cached_plan:
        return None
    payload = json.dumps({"cached_plan": cached_plan, "new_request": utterance})
    messages = [{"role": "system", "content": _SYS},
                {"role": "user", "content": payload}]
    try:
        if chat_fn is not None:
            content = chat_fn(config.adapt_model(), messages)
        else:
            import ollama
            resp = ollama.chat(model=config.adapt_model(), messages=messages,
                               format="json", think=False)
            content = resp["message"].get("content", "")
    except Exception:  # noqa: BLE001 — model down/malformed -> fall through
        return None

    adapted = _parse(content)
    return adapted if validate(cached_plan, adapted) else None
