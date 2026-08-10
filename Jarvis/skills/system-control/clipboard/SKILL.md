---
name: clipboard
description: Read and set the clipboard.
tools: clipboard_read, clipboard_set
---

# Clipboard

Read and set the Windows clipboard via `tools/clipboard.py` (pyperclip).

## Tools
- `clipboard_read` — read current clipboard text. In `_SAFE_TOOLS` (safe).
- `clipboard_set(text)` — replace clipboard text. **Not** in `_SAFE_TOOLS`: it
  overwrites whatever was there, so it runs only via an explicit trigger, not on
  the local model's own initiative.

## Failure modes (all spoken, never silent)
- `pyperclip` missing / no backend → explicit spoken line.
- Empty clipboard on read → "The clipboard is empty, sir."
- Empty text on set → asks what to copy.

## TODO
- Clipboard history (last N entries) kept in the vault, on request.
