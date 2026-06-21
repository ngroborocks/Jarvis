---
name: calendar
description: Brief the day from Google Calendar (read-only).
tools: calendar_brief
---

# Calendar

Read-only Google Calendar brief: what's coming up today. Backed by
`tools/gcal.py`, which reuses the single Calendar boundary in
`copilot/google_workspace.py` (`upcoming_events()` → `calendar_today()`) — no
duplicate API code.

## How it works

- **Brief** — `calendar_brief()` reads the primary calendar's events in the next
  ~18 hours and speaks them in start-time order ("Coming up, sir: 3:00 PM: …").
  Nothing scheduled → "Nothing on the calendar for the rest of the day."
- Also surfaced in the **daily brief** path and on "what's on my calendar".

## Read-only (Phase 7 hard rule)

The Google scope is **read-only** — this skill *briefs* the day; it does not
create, move, or cancel events. Scheduling/rescheduling is a separate,
confirm-gated build (the catalog's "schedule, reschedule" goal) and is left as a
TODO so nothing writes to the calendar without an explicit, gated step.

## Gating (rule #6)

`calendar_brief` registers `gated=True` and is NOT in
`brain/agent._SAFE_TOOLS`, so the local model cannot reach Calendar on its own.
It runs only via the explicit voice fast-path ("what's on my calendar", "my
schedule today", "any meetings" — see `voice/loop.py`), which sets
`allow_gated=True`.

## Connection

Needs Google OAuth: set `GOOGLE_CALENDAR_CREDENTIALS` to a Desktop-app OAuth
client JSON path (the SAME credential as `email-triage`). Setup steps are at the
top of `copilot/google_workspace.py`. **Until connected**, the voice fast-path
degrades to opening Google Calendar in a browser tab and says so — it never
errors.

## Voice triggers (deterministic fast-path in voice/loop.py)

- "what's on my calendar", "my schedule today", "any meetings", "check my calendar"
- "open my calendar" → opens calendar in a tab when not connected

## TODO

- Create / reschedule events (write scope), behind the confirm-gate.
- Optional: span beyond today ("what's on this week") once read-only proves out.
