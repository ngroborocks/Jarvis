---
name: news
description: Daily brief by topic and breaking alerts (DuckDuckGo backend).
tools: news
---

# News

A quick spoken news brief by topic. Backend is DuckDuckGo, reusing the existing
free instant-answer fetcher in `tools/websearch.py` (no key, no new dependency).

## How it works

- `news(topic)` → a short brief. Topic resolution: the spoken topic, else the
  `NEWS_TOPICS` env list, else a general headline query.
- Implemented in `tools/news.py`.

## Gating (rule #6)

`news` is a **gated** tool (it hits the network). It runs ONLY via an explicit
trigger — the voice loop's news fast-path sets `allow_gated=True`. It is not in
the local agent's free tool list and cannot fire by accident. The daily-brief
includes news only when `NEWS_TOPICS` is set (opt-in), so the always-on briefing
makes no surprise network calls.

## Voice triggers

- "what's the news", "any news", "latest news", "headlines"
- "news about <topic>", "news on <topic>"

## TODO

- Richer headline lists (e.g. the `ddgs` package) if instant-answers prove thin.
- Breaking-alert push via the `monitoring` skill (ntfy) once that lands.
