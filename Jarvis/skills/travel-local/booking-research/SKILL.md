---
name: booking-research
description: Research flights, hotels, and options (no booking).
tools: web_search, summarize_url
---

# Booking Research

RESEARCH travel options by REUSING the gated `web_search` and `summarize_url`
(digest a specific listing/page). The smart lane compares and summarises.

## Status: RESEARCH ONLY — booking is deferred
Actually **booking/paying** is an external account WRITE (spends money) and is
**not built** — flagged as a confirm-gated TODO needing a provider integration +
sign-off. Jarvis researches and presents options; Neil books.

## Gating (rule #6)
Both reused tools are gated (explicit trigger only).

## Failure modes (all spoken)
- No result / fetch error → explicit spoken lines (inherited), never a traceback.

## TODO
- Confirm-gated booking via a travel API (needs keys + Neil's sign-off).
