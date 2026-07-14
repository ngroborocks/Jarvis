"""TIER 2 — automation template galleries (Zapier, IFTTT, RoutineHub).

Polite fetch of PUBLIC listing pages: robots.txt respected, plain UA, >=2s/host,
titles + short descriptions only, raw HTML cached to raw_cache/ (gitignored). Titles are
IDEAS; the distillery rewrites everything. Any source that blocks/fails degrades
gracefully (logged, skipped) — the caller reallocates its quota to Tier 1.
"""
from __future__ import annotations

import re
import time
import urllib.robotparser
import urllib.request
from html import unescape
from urllib.parse import urlparse

import config

UA = "jarvis-distillery/1.0 (polite research bot; 2s crawl-delay)"
MIN_DELAY = 2.5
_last_hit: dict[str, float] = {}

# Public listing pages (titles/descriptions are server-rendered or in embedded JSON).
SOURCES = [
    ("zapier", "https://zapier.com/templates"),
    ("ifttt", "https://ifttt.com/explore"),
    ("routinehub", "https://routinehub.co/popular/"),
]


def _allowed(url: str) -> bool:
    try:
        pr = urlparse(url)
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(f"{pr.scheme}://{pr.netloc}/robots.txt")
        rp.read()
        return rp.can_fetch(UA, url)
    except Exception:
        return True                       # no robots -> allowed


def _polite_get(url: str) -> str | None:
    host = urlparse(url).netloc
    wait = MIN_DELAY - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                   "Accept": "text/html"})
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        print(f"[t2] fetch failed {url}: {e}")
        return None


def _extract(html: str) -> list[str]:
    """Best-effort: pull short human title/description strings from embedded JSON
    and headings. Returns candidate idea strings (deduped, length-bounded)."""
    out: list[str] = []
    # JSON-LD name/description fields
    for m in re.finditer(r'"(?:name|headline|description)"\s*:\s*"([^"]{8,120})"', html):
        out.append(unescape(m.group(1)))
    # visible headings / card titles
    for m in re.finditer(r"<h[23][^>]*>(.*?)</h[23]>", html, re.S):
        t = unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
        if 8 <= len(t) <= 120:
            out.append(t)
    # dedupe, drop nav/boilerplate
    seen, clean = set(), []
    bad = ("sign up", "log in", "privacy", "cookie", "terms", "pricing", "©")
    for t in out:
        k = t.lower().strip()
        if k in seen or any(b in k for b in bad) or not re.search(r"[a-z]", k):
            continue
        seen.add(k)
        clean.append(t.strip())
    return clean


def fetch_items(cap: int = 200) -> list[dict]:
    items: list[dict] = []
    config.RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES:
        if len(items) >= cap:
            break
        if not _allowed(url):
            print(f"[t2] robots.txt disallows {url} — skipping")
            continue
        html = _polite_get(url)
        if not html:
            continue
        (config.RAW_CACHE_DIR / f"tier2_{name}.html").write_text(html, encoding="utf-8")
        got = _extract(html)
        print(f"[t2] {name}: {len(got)} candidate ideas")
        for t in got:
            if len(items) >= cap:
                break
            items.append({"text": t, "source_tier": f"T2-{name}", "source_ref": url})
    return items


if __name__ == "__main__":
    it = fetch_items(30)
    print(f"tier2 total candidates: {len(it)}")
    for x in it[:10]:
        print("  -", x["source_tier"], "::", x["text"][:80])
