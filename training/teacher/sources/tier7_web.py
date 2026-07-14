"""TIER 7 — web-search-backed task IDEAS via OpenRouter's :online web plugin.

Asks a web-grounded GLM for real-world "things people want their desktop/voice assistant
to automate", returns them as raw IDEAS for the distillery (rewritten, deduped, firewall
applies). Light usage (a few calls). Degrades gracefully to [] if the plugin errors.
"""
from __future__ import annotations
import json
import re
import time
import urllib.error
import urllib.request
import config

LICENSE = "web (OpenRouter :online) — ideas only, rewritten"
QUERIES = [
    "common tasks people automate on their Windows PC with a voice assistant",
    "things users wish their AI desktop assistant could do for notes, reminders, files",
    "popular desktop automation ideas for productivity and system control",
]


def _key() -> str:
    for line in (config.JARVIS_DIR / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("OPENROUTER_API_KEY="):
            return line.split("=", 1)[1].strip()
    return ""


def _online(query: str, key: str) -> list[str]:
    prompt = (f"Search the web about: {query}. Then list 10 concise, concrete task ideas a "
              "user would speak to a local PC voice assistant (one per line, imperative, "
              "no numbering, no source names or URLs).")
    body = json.dumps({"model": "z-ai/glm-5.2:online",
                       "messages": [{"role": "user", "content": prompt}],
                       "max_tokens": 700, "temperature": 0.7}).encode("utf-8")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
               "X-Title": "Jarvis web ideas"}
    try:
        req = urllib.request.Request(f"{config.OPENROUTER_BASE_URL}/chat/completions",
                                     data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read().decode("utf-8"))
        txt = d["choices"][0]["message"].get("content", "")
        out = []
        for ln in txt.splitlines():
            ln = re.sub(r"^\s*[-*\d.\)]+\s*", "", ln).strip()
            ln = re.sub(r"https?://\S+", "", ln).strip()
            if 8 <= len(ln) <= 140 and re.search(r"[a-z]", ln):
                out.append(ln)
        return out
    except Exception as e:  # noqa: BLE001
        print(f"[t7] online query failed: {e}")
        return []


def fetch_items(cap: int = 40) -> list[dict]:
    key = _key()
    if not key:
        return []
    items, seen = [], set()
    for q in QUERIES:
        if len(items) >= cap:
            break
        for idea in _online(q, key):
            if idea.lower() in seen or len(items) >= cap:
                continue
            seen.add(idea.lower())
            items.append({"text": idea, "source_tier": "T7-WEB", "source_ref": "online"})
        time.sleep(1)
    if items:
        (config.RAW_CACHE_DIR / "tier7_web.json").write_text(
            json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    return items
