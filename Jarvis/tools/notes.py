"""
Voice notes — quick capture into the long-term vault (raw/ tier).

History: "Add a note saying buy milk tomorrow" was the agent's most reliable
confabulation — no notes tool existed, so the 8B model would open a random file
and claim "note added". A real tool fixed that (2026-06-12), originally writing
to ~/Documents/jarvis_notes.md. Now that the vault exists (tier-three memory),
the catalog defines `notes` as "quick capture into the vault raw/", so notes
live there: durable, linkable, Obsidian-visible, and survive FORGET-ALL (the
vault is FORGET-protected; only a guarded PURGE removes it).

Migration: on first use, any existing ~/Documents/jarvis_notes.md is imported
into the vault (one note-tagged capture) and the original renamed to
`jarvis_notes.md.bak`, so no prior notes are orphaned. Idempotent + a clean
no-op when the file is absent.

Tool names + voice triggers are UNCHANGED — only the storage moved:
  note_add(text)    capture one note into vault/raw/ (tagged 'note')
  note_read()       read back the most recent notes (up to 5)
"""

import os
import time
from pathlib import Path

from memory import vault
from tools import registry

# Legacy location (pre-vault). Migrated into the vault on first use.
LEGACY_NOTES_FILE = Path(os.path.expanduser("~")) / "Documents" / "jarvis_notes.md"
LEGACY_BAK = LEGACY_NOTES_FILE.with_suffix(LEGACY_NOTES_FILE.suffix + ".bak")

_NOTE_TAG = "note"
_migrated = False


def migrate_documents_notes() -> Path | None:
    """One-time, idempotent import of the legacy Documents notes file into the
    vault BEFORE the repoint takes effect. Returns the vault path of the imported
    note, or None if there was nothing to migrate. The original is renamed to
    `<name>.bak` so the data is preserved, never deleted."""
    if not LEGACY_NOTES_FILE.exists():
        return None
    try:
        content = LEGACY_NOTES_FILE.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return None
    path = None
    if content:
        stamp = time.strftime("%Y-%m-%d")
        path = vault.capture(
            "Imported from Documents/jarvis_notes.md:\n\n" + content,
            title=f"imported notes {stamp}",
            tags=[_NOTE_TAG, "imported"],
        )
    # Move the original aside so it isn't re-migrated and the data is preserved.
    try:
        os.replace(LEGACY_NOTES_FILE, LEGACY_BAK)
    except OSError:
        pass
    return path


def _ensure_migrated() -> None:
    global _migrated
    if _migrated:
        return
    try:
        migrate_documents_notes()
    except Exception as e:                       # migration must never break a note op
        print(f"[notes] legacy migration skipped: {e}")
    _migrated = True


def _tags_of(text: str) -> list[str]:
    """Read the `tags: [...]` line out of a note's leading YAML frontmatter."""
    if not text.startswith("---"):
        return []
    end = text.find("\n---", 3)
    block = text[3:end] if end != -1 else text
    for line in block.splitlines():
        s = line.strip()
        if s.startswith("tags:"):
            inside = s[len("tags:"):].strip().strip("[]")
            return [t.strip().lower() for t in inside.split(",") if t.strip()]
    return []


def _body(text: str) -> str:
    """Strip leading YAML frontmatter, return the note body."""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            return text[end + 4:].strip()
    return text.strip()


def _note_files() -> list[Path]:
    """All note-tagged captures in the vault raw/ tier, newest first."""
    raw = vault.raw_dir()
    if not raw.exists():
        return []
    notes = []
    for p in raw.glob("*.md"):
        try:
            txt = p.read_text(encoding="utf-8")
        except OSError:
            continue
        if _NOTE_TAG in _tags_of(txt):
            notes.append(p)
    return sorted(notes, key=lambda p: p.stat().st_mtime, reverse=True)


def _note_add(text: str) -> str:
    _ensure_migrated()
    text = (text or "").strip().strip('"')
    if not text:
        raise registry.ToolError("note what, sir?")
    if len(text) > 500:
        raise registry.ToolError("that note is over 500 characters — shorter, sir")
    vault.capture(text, title=text[:48], tags=[_NOTE_TAG])
    try:
        from ui import state_bus
        state_bus.event(f"note: {text[:30]}")
    except Exception:
        pass
    return f"Noted, sir: {text}"


def _note_read() -> str:
    _ensure_migrated()
    notes = _note_files()
    if not notes:
        return "No notes yet, sir."
    recent = notes[:5]
    snippets = []
    for p in recent:
        body = _body(p.read_text(encoding="utf-8", errors="ignore"))
        snippets.append(body.splitlines()[0] if body else p.stem)
    return f"Your last {len(recent)} notes, sir: " + " … ".join(snippets)


registry.register("note_add", _note_add,
                  description="Save a note for the user (captured into the vault). "
                              "Use when asked to note/remember something down.")
registry.register("note_read", _note_read,
                  description="Read back the user's most recent saved notes.")
