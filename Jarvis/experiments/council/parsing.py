"""
Tiny, dependency-free parsers for model replies. The council asks for JSON but
8B local models are sloppy, so these tolerate code fences / surrounding prose and
fall back gracefully. Self-contained so the harness stays isolated.
"""

from __future__ import annotations

import json
import re


def _coerce_item(item) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        return str(item.get("subgoal") or item.get("step")
                   or item.get("text") or "").strip()
    return str(item).strip()


def parse_json_array(raw: "str | None") -> list[str]:
    """Pull an ordered list of strings out of a model reply. Tolerant of fences
    and prose; falls back to numbered/bulleted lines."""
    if not raw:
        return []
    s = raw.strip()
    a, b = s.find("["), s.rfind("]")
    if a != -1 and b > a:
        try:
            data = json.loads(s[a:b + 1])
        except (ValueError, TypeError):
            data = None
        if isinstance(data, list):
            out = [t for t in (_coerce_item(it) for it in data) if t]
            if out:
                return out
    lines = [re.sub(r"^\s*(?:\d+[.)]|[-*])\s*", "", ln).strip()
             for ln in s.splitlines()]
    return [ln for ln in lines if ln]


def parse_json_obj(raw: "str | None") -> dict:
    """Pull the first JSON object out of a model reply, or {} if none parses."""
    if not raw:
        return {}
    s = raw.strip()
    a, b = s.find("{"), s.rfind("}")
    if a == -1 or b <= a:
        return {}
    try:
        data = json.loads(s[a:b + 1])
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def coerce_str_list(val, cap: "int | None" = None) -> list[str]:
    """Best-effort list-of-strings from an arbitrary JSON value."""
    out: list[str] = []
    if isinstance(val, list):
        out = [t for t in (_coerce_item(it) for it in val) if t]
    return out[:cap] if cap else out
