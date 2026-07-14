"""TIER 3 — Reddit demand mining (public JSON endpoints, unauthenticated).

Uses reddit's `.json` listing endpoints, a proper UA, and >=3s between requests. Pulls
thread titles + selftext (IDEAS only) from automation subreddits, caches raw JSON to
raw_cache/ (gitignored). FIREWALL: no usernames, no verbatim carryover — the distillery
fully rewrites every accepted item. On 403/429 or any block, degrade gracefully
(logged, skipped); the caller reallocates quota to Tier 1.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

import config

UA = "jarvis-distillery/1.0 (personal research; contact: local)"
MIN_DELAY = 3.2
SUBREDDITS = ["tasker", "shortcuts", "HomeAssistant", "LocalLLaMA"]
QUERIES = ["what do you automate", "wish my assistant could", "daily automation"]
_last = 0.0


def _get(url: str) -> dict | None:
    global _last
    wait = MIN_DELAY - (time.time() - _last)
    if wait > 0:
        time.sleep(wait)
    _last = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001
        print(f"[t3] fetch failed {url}: {e}")
        return None


def fetch_items(cap: int = 150) -> list[dict]:
    items: list[dict] = []
    config.RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    raw_dump = []
    for sub in SUBREDDITS:
        for q in QUERIES:
            if len(items) >= cap:
                break
            url = (f"https://www.reddit.com/r/{sub}/search.json?q="
                   f"{urllib.parse.quote(q)}&restrict_sr=1&sort=relevance&limit=25")
            data = _get(url)
            if not data or "data" not in data:
                continue
            for child in data["data"].get("children", []):
                if len(items) >= cap:
                    break
                d = child.get("data", {})
                title = (d.get("title") or "").strip()
                body = (d.get("selftext") or "").strip()
                if not title:
                    continue
                # IDEA text = title + a little context; usernames are never included.
                text = title if not body else f"{title}. {body[:280]}"
                items.append({"text": text, "source_tier": f"T3-r/{sub}",
                              "source_ref": q})
                raw_dump.append({"sub": sub, "q": q, "title": title})
    if raw_dump:
        (config.RAW_CACHE_DIR / "tier3_reddit.json").write_text(
            json.dumps(raw_dump, ensure_ascii=False, indent=1), encoding="utf-8")
    return items


if __name__ == "__main__":
    it = fetch_items(20)
    print(f"tier3 total threads: {len(it)}")
    for x in it[:8]:
        print("  -", x["source_tier"], "::", x["text"][:80])
