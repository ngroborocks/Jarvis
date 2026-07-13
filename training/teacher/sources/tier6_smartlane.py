"""TIER 6 — mine real past requests from vault/traces/smartlane.jsonl as seed IDEAS.

Internal source (the user's own past utterances), fed through the distillery like any
other idea (rewritten to clean voice phrasing, dedup, no verbatim carryover of any reply).
"""
from __future__ import annotations
import json
import config

LICENSE = "internal (user's own traces)"


def fetch_items(cap: int = 40) -> list[dict]:
    path = config.JARVIS_DIR / "vault" / "traces" / "smartlane.jsonl"
    if not path.exists():
        return []
    items, seen = [], set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or len(items) >= cap:
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        heard = (r.get("heard") or "").strip()
        # strip the wake prefix; use only the request text as an IDEA
        low = heard.lower()
        for w in ("hey jarvis", "ok jarvis", "jarvis"):
            if low.startswith(w):
                heard = heard[len(w):].lstrip(" ,")
                break
        if len(heard) < 6 or heard.lower() in seen:
            continue
        seen.add(heard.lower())
        items.append({"text": heard, "source_tier": "T6-SMARTLANE",
                      "source_ref": r.get("outcome", "?")})
    return items
