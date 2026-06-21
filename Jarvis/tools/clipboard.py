"""
Clipboard access (System-control batch).

Local, no network. REUSES `pyperclip` (already installed). Two tools:

- `clipboard_read()` — read the current clipboard text (safe; in `_SAFE_TOOLS`).
- `clipboard_set(text)` — replace the clipboard text. Low-risk (it doesn't touch
  files), but it OVERWRITES whatever was on the clipboard, so it is kept OUT of
  `_SAFE_TOOLS` — the local model can read the clipboard but not silently clobber
  it; setting runs only via an explicit trigger.

Every failure (pyperclip missing, no clipboard backend, empty) returns an
explicit spoken line — never a silent empty, never an uncaught traceback.
"""

from tools import registry


def _clip():
    try:
        import pyperclip
        return pyperclip
    except Exception:
        return None


def clipboard_read(_: str | None = None) -> str:
    """Read the clipboard's current text."""
    clip = _clip()
    if clip is None:
        return ("I can't reach the clipboard, sir — the pyperclip package isn't "
                "installed.")
    try:
        text = clip.paste()
    except Exception as e:                       # no backend / OS error
        return f"I couldn't read the clipboard, sir: {e}."
    if not text:
        return "The clipboard is empty, sir."
    preview = text if len(text) <= 300 else text[:300] + "…"
    return f"Clipboard, sir: {preview}"


def clipboard_set(text: str) -> str:
    """Replace the clipboard text."""
    if not (text or "").strip():
        return "What should I put on the clipboard, sir?"
    clip = _clip()
    if clip is None:
        return ("I can't reach the clipboard, sir — the pyperclip package isn't "
                "installed.")
    try:
        clip.copy(text)
    except Exception as e:
        return f"I couldn't set the clipboard, sir: {e}."
    return "Copied to your clipboard, sir."


registry.register("clipboard_read", clipboard_read,
                  description="Read the clipboard's current text (local).")
# Not in _SAFE_TOOLS: setting overwrites the clipboard -> explicit trigger only.
registry.register("clipboard_set", clipboard_set,
                  description="Replace the clipboard text (local; explicit "
                              "trigger).")
