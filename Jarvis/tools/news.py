"""
News — a quick brief by topic (Phase 3 information lane).

Backend: DuckDuckGo, REUSING the existing free instant-answer fetcher in
tools/websearch.py (no new dependency, no key) — the catalog specifies a
DuckDuckGo backend and we don't duplicate the HTTP code.

GATED (rule #6 / batch rule: network calls go through the gate). Registered with
gated=True; reachable only via an explicit trigger — the voice loop's
"what's the news…" fast-path sets allow_gated=True, like web_search. The
daily-brief uses the same fetch through an OPT-IN source (NEWS_TOPICS) so the
always-on briefing makes no surprise network calls.

Topic resolution: explicit argument first, else NEWS_TOPICS (comma list, first
used), else a general headline query.
"""

import os

from tools import registry, websearch


def _fetch_headlines(topic: str) -> str:
    """Pull a short news brief for `topic` from DuckDuckGo (reused fetcher)."""
    query = f"latest {topic} news" if topic else "today's top news headlines"
    return websearch._duckduckgo(query)


def get_news(topic: str | None = None) -> str:
    """Brief the user on `topic` (or the configured/default topics)."""
    topic = (topic or "").strip()
    if not topic:
        configured = os.getenv("NEWS_TOPICS", "").split(",")
        topic = next((t.strip() for t in configured if t.strip()), "")
    try:
        answer = _fetch_headlines(topic)
    except registry.ToolError:
        raise
    except Exception as e:
        raise registry.ToolError(f"news lookup failed: {e}") from e
    label = topic or "the headlines"
    if not answer:
        return f"I couldn't pull anything on {label} just now, sir."
    return f"On {label}, sir: {answer}"


# GATED — rule #6. Reachable only via an explicit trigger (allow_gated=True).
registry.register("news", get_news, gated=True,
                  description="GATED news brief by topic (DuckDuckGo backend; "
                              "explicit trigger only).")
