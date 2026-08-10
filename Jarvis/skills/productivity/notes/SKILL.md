---
name: notes
description: Quick capture into the vault raw/ tier.
tools: note_add, note_read
---

# Notes

Quick, durable capture of things Neil wants remembered. Notes are written into
the long-term vault's `raw/` tier (`memory/vault.py` → `vault.capture(...)`,
tagged `note`), so they are searchable, Obsidian-visible, and persist.

## How it works

- **Capture** — `note_add(text)` writes one note into `vault/raw/` tagged `note`.
- **Read back** — `note_read()` returns the 5 most recent note-tagged captures.
- Implemented in `tools/notes.py`; reuses the vault, adds no new storage.

## Voice triggers (deterministic fast-path in voice/loop.py)

- "add a note saying buy milk", "note down call the dentist", "jot down …"
- "read my notes", "what are my notes", "read back my notes"

## Migration (one-time, automatic)

The legacy `~/Documents/jarvis_notes.md` (pre-vault storage) is imported into the
vault on first use as a single `note`-tagged capture, and the original is renamed
to `jarvis_notes.md.bak` — no notes are orphaned. No-op if the file is absent.

## FORGET-ALL behavior

**Notes SURVIVE a FORGET-ALL.** They live in the vault (`raw/`), which is
FORGET-protected (`memory/forget_guard.py`); FORGET-ALL only wipes in-RAM working
memory (the conversation), not the vault. So a FORGET-ALL clears what Jarvis was
*talking about* but keeps Neil's captured notes. Only a guarded PURGE removes the
vault. This is deliberate: notes are durable knowledge, not conversation state.

## TODO

- Optional: a `note_search` trigger over vault notes (vault.search already exists).
- Optional: promote a note from `raw/` to `wiki/` when it becomes durable knowledge.
