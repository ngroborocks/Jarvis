"""
Gated web search (Phase 3B).

CLAUDE.md HARD RULE #6: web search is NEVER in the default toolset; it runs only
on an explicit trigger. Enforcement is two-fold:
  1. registered with gated=True, so registry.run() refuses it unless the caller
     passes allow_gated=True;
  2. the voice loop only sets allow_gated=True on an explicit "search the web…"
     phrase (see voice/loop.py).

Backend: DuckDuckGo. We use the free Instant Answer API over stdlib urllib (no
key, no third-party package). It's lightweight and good for definitions/facts; if
you later want full result lists, swap in the `ddgs` package behind this same
function. [FLAG — verify on hardware / network.]
"""

import json
import urllib.parse
import urllib.request

from tools import config, registry
from tools import search_router, ai_search


def _duckduckgo(query: str) -> str:
    """Return a short answer from DuckDuckGo's instant-answer API ('' if none)."""
    url = "https://api.duckduckgo.com/?" + urllib.parse.urlencode(
        {"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Jarvis/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception as e:
        raise registry.ToolError(f"web search failed: {e}") from e

    # Prefer a direct abstract; fall back to the first related-topic blurb.
    answer = (data.get("AbstractText") or data.get("Answer") or "").strip()
    if not answer:
        for topic in data.get("RelatedTopics", []):
            if isinstance(topic, dict) and topic.get("Text"):
                answer = topic["Text"].strip()
                break
    return answer[:600]


def _search(query: str) -> str:
    """
    Smart router: a SIMPLE query goes to DuckDuckGo (fast/free); a COMPLEX one
    goes to the AI search (Gemini/Grok) when AI_SEARCH_AUTO is on and a key is
    configured. DuckDuckGo coming up empty also escalates to the AI as a fallback.
    """
    if not query or not query.strip():
        raise registry.ToolError("web_search: empty query")

    want_ai = config.AI_SEARCH_AUTO and ai_search.has_key()
    if want_ai and search_router.is_complex(query):
        try:
            return ai_search._ai_search(query)
        except ai_search.NoProviderKey:
            pass                                  # key vanished; fall through to DDG

    answer = _duckduckgo(query)
    if answer:
        return answer

    # Nothing from DuckDuckGo — try the AI as a fallback if we can.
    if want_ai:
        try:
            return ai_search._ai_search(query)
        except registry.ToolError:
            pass
    return f"I couldn't find a clear answer for {query!r}, sir."


# GATED — rule #6. Only runnable via registry.run(..., allow_gated=True).
registry.register("web_search", _search, gated=True,
                  description="GATED web search; routes complex queries to AI (explicit trigger only).")
