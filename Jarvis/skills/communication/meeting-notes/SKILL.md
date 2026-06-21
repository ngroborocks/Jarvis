---
name: meeting-notes
description: Capture and summarise meeting notes.
tools: note_add, note_read, transcribe_file
---

# Meeting Notes

Capture meeting notes by REUSING existing tools — no new store:
- `note_add` / `note_read` — jot and read notes (vault-backed, tagged `note`).
- `transcribe_file` — turn a recorded meeting (audio file) into text, which the
  smart lane then summarises into action items.

## FORGET-ALL
Notes live in the FORGET-protected vault → meeting notes **survive FORGET-ALL**.

## Failure modes (all spoken)
- Inherited from `note_add`/`transcribe_file` — explicit spoken lines (missing
  file, empty, etc.); never silent, never a traceback.

## TODO
- One-shot "summarise this transcript into action items + owners" helper.
