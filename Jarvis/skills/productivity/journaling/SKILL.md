---
name: journaling
description: Keep a dated personal journal.
tools: journal_add, journal_read
---

# Journaling

A dated personal journal in the vault (`vault/journal-entries.md`) via
`tools/journaling.py`. Reuses the same vault root as `tasks`/`notes`.

## How it works
- `journal_add(text)` — appends a timestamped entry.
- `journal_read()` — reads back the last few entries.

Distinct from `journal.md` (verbatim conversation log for memory reload) and
`memory/thoughts/` (per-turn telemetry) — this is Neil's own reflective journal.

## FORGET-ALL behavior
In the FORGET-protected vault, so journal entries **survive FORGET-ALL**; only a
guarded PURGE could remove them. Append/read only — never deletes.

## Failure modes (all spoken, never silent)
- Empty entry → asks what to write. Empty journal on read → explicit line.
- I/O error → a spoken ToolError, never a traceback.

## TODO
- Optional mood/tag prompts and a weekly journal recap into the daily brief.
