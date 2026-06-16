---
name: stocks-watch
description: Glance at prices. Information only, not financial advice.
---

# Stocks Watch

Glance at publicly available prices and explain general market concepts.

## How it's handled
Quotes/figures come via the **gated** web/AI-search lane on an explicit trigger
(no automatic polling, no portfolio sync). There is deliberately **no trading or
money-movement tool** — see Boundaries.

## Failure modes (all spoken)
- No data / network error from the search lane → an explicit spoken line.

## TODO
- Optional read-only quote fetch behind a gated tool, if Neil wants live prices.

## Boundaries

**Information only — NOT financial advice.** This skill may report prices,
ranges, and publicly available figures and explain general concepts. It must
NOT: recommend buying/selling/holding any security, suggest position sizes or
allocations, predict prices, or tailor guidance to Neil's finances. It does not
place trades or move money. For any actual investment decision it defers to a
licensed financial professional, and says so.
