---
name: focus
description: Run a focus/pomodoro session. (Timer deferred.)
---

# Focus

Help Neil focus — a pomodoro-style session and fewer distractions.

## How it's handled / what's deferred
- The **interval timer** (25-on / 5-off with spoken nudges) needs a
  Supervisor-owned clock; editing `supervisor.py` is out of scope (hard rule), so
  the timed loop is **deferred** (flagged TODO), not built.
- **Closing distracting windows/tabs** touches the desktop destructively, so it
  stays behind the existing confirm-gate / explicit "close that tab" path
  (`tab_close`) rather than auto-acting.
- Logging a focus session to the journal reuses `journal_add`.

This is a smart-lane + reuse skill today; the autonomous timer is the missing
piece and is intentionally not built unattended.

## Failure modes (all spoken)
- Any reused tool degrades to a spoken line; no silent failures.

## TODO
- Supervisor-owned pomodoro timer with spoken start/stop (needs sign-off).
