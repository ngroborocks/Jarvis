---
name: web-search
description: Search the web for quick facts (gated).
tools: web_search
---

# Web Search

Quick web lookups via the existing **gated** `web_search` tool
(`tools/websearch.py`, DuckDuckGo backend) — no new code.

## Gating (rule #6)
`web_search` is `gated=True` and NOT in `_SAFE_TOOLS`. It fires only on an
explicit search trigger (`voice/loop.py` sets `allow_gated=True`); complex/recency
queries can route to the AI-search lane (`ai_search`, also gated) when a provider
key is configured. The local model can never search on its own.

## Failure modes (all spoken)
- No result → an explicit "I couldn't find anything" line (see `tools/websearch.py`).
- Network error → a spoken line, never a traceback.

## TODO
- Swap in a richer results backend (`ddgs`) if instant-answers stay thin.
