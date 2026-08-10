"""
Search complexity classifier (Phase 3B+).

Decides whether a search query is SIMPLE (a single look-up best served by
DuckDuckGo's fast, free instant-answer API) or COMPLEX (comparison / reasoning /
synthesis / recency — better answered by a web-grounded AI like Gemini or Grok).

Deliberately a cheap, deterministic heuristic — no model call just to decide
whether to call a model. Tuned to favour DuckDuckGo for short factual questions
and escalate when the query asks for analysis, comparison, freshness, or is long.
"""

import re

# Signals that a query wants reasoning/synthesis rather than a single fact.
_COMPLEX_WORDS = (
    "compare", "comparison", "versus", " vs ", "vs.", "difference between",
    "explain", "why", "how do", "how does", "how to", "pros and cons",
    "advantages", "best", "worst", "should i", "recommend", "review",
    "analyze", "analyse", "summarize", "summarise", "trade-off", "tradeoff",
    "worth it", "which is", "what's better", "pick between",
)

# Signals the answer must be current — DuckDuckGo's static abstracts go stale.
_RECENCY_WORDS = (
    "latest", "newest", "today", "this week", "right now", "currently",
    "recent", "news", "2025", "2026", "price", "release date", "just announced",
)

# Plainly simple single-fact openers — keep these on DuckDuckGo even if longish.
_SIMPLE_OPENERS = (
    "what is", "what's", "who is", "who's", "where is", "when is", "when was",
    "define", "definition of", "capital of", "how tall", "how old", "how far",
    "how many",
)


def is_complex(query: str) -> bool:
    """Return True if `query` should go to the AI search rather than DuckDuckGo."""
    q = f" {query.strip().lower()} "
    word_count = len(query.split())

    if any(w in q for w in _COMPLEX_WORDS):
        return True
    if any(w in q for w in _RECENCY_WORDS):
        return True
    # Short, clearly-factual openers stay simple.
    if any(q.strip().startswith(o) for o in _SIMPLE_OPENERS) and word_count <= 9:
        return False
    # Multi-clause questions (commas / "and" / multiple question marks) are complex.
    if query.count("?") > 1 or query.count(",") >= 2 or re.search(r"\band\b", q):
        return True
    # Long queries tend to want synthesis.
    return word_count > 12
