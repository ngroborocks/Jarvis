---
name: monitoring
description: Watch a page or value and flag changes.
tools: web_search, summarize_url
---

# Monitoring

Keep an eye on a web page or a value and surface changes. Today it does **on-
demand checks** by REUSING `web_search` / `summarize_url` ("check X for me") and
can fold a watched item into the daily brief.

## Deferred: proactive/scheduled alerts

True background polling + push alerts needs a scheduler/timer owned by the
Supervisor. Editing `supervisor.py` is OUT OF SCOPE for this work (hard rule), so
**scheduled alerting is deferred** — flagged here, not built. The reusable path
when it lands is the routine engine (`routines/engine.py`) + the briefing
(`copilot/briefing.py`) firing on a clock, plus `ntfy` for phone push (Phase 8
backlog).

## Gating (rule #6)
On-demand checks use the gated network tools (explicit trigger only).

## Failure modes (all spoken)
- Inherited from `web_search` / `summarize_url` — explicit spoken lines, never a
  silent empty or a traceback.

## TODO
- Scheduled monitor + alert (needs a Supervisor-owned timer — Neil's sign-off).
