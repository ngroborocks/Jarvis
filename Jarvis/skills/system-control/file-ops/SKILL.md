---
name: file-ops
description: Search, read, open, and list files. (Delete/move = deferred.)
tools: file_search, file_read, file_open, folder_list
---

# File Ops

Find and read files by REUSING the Phase-4 file tools (`tools/files.py`) — no new
file code:
- `file_search` — by name / content (ripgrep or Python fallback).
- `file_read` — read a file's text.
- `file_open` — open in the default app.
- `folder_list` — list a folder.

## Rule #8 + deferred destructive ops

All four refuse any path inside the protected Jarvis folder (`_rule8_guard` in
`tools/files.py`). **Delete / move / rename / overwrite are a destructive scope**
and are NOT built unattended — they belong behind the confirm gate (Phase-4 rule:
"NEVER deletes, moves, or overwrites without explicit confirmation"). Read/search
/open stay autonomous.

## Failure modes (all spoken)
- No match → an explicit "I couldn't find…" line (see `tools/files.py`).
- Protected/again-missing path → a spoken refusal, never a traceback.

## TODO
- Confirm-gated `file_move` / `file_delete` (needs Neil's sign-off).
