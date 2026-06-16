"""
Voice notes (2026-06-12): the #1 confabulation trap, made real.

"Add a note saying buy milk tomorrow" was the agent's most reliable lie —
no notes tool existed, so the 8B model would open a random file and claim
"note added". Now the capability exists: notes append to a dated markdown
file in Neil's Documents (OUTSIDE the Jarvis folder — rule #8 untouched).

Registered tools:
  note_add(text)    append one timestamped note; replies "Noted, sir."
  note_read()       speak back the most recent notes (up to 5)
"""

import os
import time
from pathlib import Path

from tools import registry

NOTES_FILE = Path(os.path.expanduser("~")) / "Documents" / "jarvis_notes.md"


def _note_add(text: str) -> str:
    text = (text or "").strip().strip('"')
    if not text:
        raise registry.ToolError("note what, sir?")
    if len(text) > 500:
        raise registry.ToolError("that note is over 500 characters — shorter, sir")
    NOTES_FILE.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M")
    with open(NOTES_FILE, "a", encoding="utf-8") as f:
        f.write(f"- [{stamp}] {text}\n")
    try:
        from ui import state_bus
        state_bus.event(f"note: {text[:30]}")
    except Exception:
        pass
    return f"Noted, sir: {text}"


def _note_read() -> str:
    if not NOTES_FILE.exists():
        return "No notes yet, sir."
    lines = [l.strip("- \n") for l in
             NOTES_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not lines:
        return "No notes yet, sir."
    recent = lines[-5:]
    return f"Your last {len(recent)} notes, sir: " + " … ".join(recent)


registry.register("note_add", _note_add,
                  description="Save a note for the user (appends to his "
                              "notes file). Use when asked to note/remember "
                              "something down.")
registry.register("note_read", _note_read,
                  description="Read back the user's most recent saved notes.")
