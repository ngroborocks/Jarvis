---
name: reminders
description: Store reminders. (Timed alerts deferred.)
tools: reminder_add, reminder_list
---

# Reminders

A durable reminder list in the vault (`vault/reminders.md`, Obsidian checklist)
via `tools/reminders.py`. Reuses the tasks/notes vault root.

## How it works
- `reminder_add(text)` — stores a reminder; any time phrase ("tomorrow 9am") is
  kept verbatim with it.
- `reminder_list()` — reads open reminders.

## Deferred: proactive timed alerts
**Firing** a reminder at its time needs a Supervisor-owned timer. Editing
`supervisor.py` is out of scope (hard rule), so the alarm half is a flagged TODO,
not built — `reminder_add` says so out loud when it saves. Storing/listing work
now; nothing is lost when the timer is wired later.

## FORGET-ALL behavior
In the FORGET-protected vault → reminders **survive FORGET-ALL**.

## Failure modes (all spoken, never silent)
- Empty text → asks what to remind. No reminders → explicit line.
- I/O error → a spoken ToolError, never a traceback.

## TODO
- Supervisor-owned timer + desktop/ntfy alert at the due time (Neil's sign-off).
