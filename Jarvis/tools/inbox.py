"""
Watched inbox folder (Phase 4B).

Neil can drop a file into `~/Desktop/jarvis_inbox/` and say "Jarvis, read what I
just dropped in" — Jarvis finds the newest file there and summarizes it. The
folder is OUTSIDE the protected Jarvis project folder (rule #8).

For automatic watching (fires as soon as a file appears), we try `watchdog`; if
it's not installed we fall back to a polling approach that checks on every
"read what I just dropped in" request instead of listening continuously.

Registered tools:
  inbox_latest()      return path of the newest file in the inbox (or None)
  inbox_read()        summarize the newest inbox file
"""

import os
import threading
from pathlib import Path

from tools import registry

INBOX_DIR = Path.home() / "Desktop" / "jarvis_inbox"

_on_new_file = None     # optional callback(path) set by the watcher
_lock = threading.Lock()
_latest: Path | None = None


def _get_latest() -> Path | None:
    """Return the most-recently-modified file in the inbox, or None."""
    if not INBOX_DIR.exists():
        return None
    files = [p for p in INBOX_DIR.iterdir() if p.is_file()]
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def _start_watchdog() -> bool:
    """Try to start a watchdog observer. Returns True on success."""
    try:
        from watchdog.observers import Observer
        from watchdog.events import FileSystemEventHandler

        class _Handler(FileSystemEventHandler):
            def on_created(self, event):
                if not event.is_directory:
                    with _lock:
                        global _latest
                        _latest = Path(event.src_path)
                    if _on_new_file:
                        _on_new_file(Path(event.src_path))

        INBOX_DIR.mkdir(parents=True, exist_ok=True)
        obs = Observer()
        obs.schedule(_Handler(), str(INBOX_DIR), recursive=False)
        obs.daemon = True
        obs.start()
        return True
    except ImportError:
        return False


def start_inbox_watcher(on_new_file=None) -> None:
    """Start watching the inbox. Called from the Supervisor."""
    global _on_new_file
    _on_new_file = on_new_file
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    if not _start_watchdog():
        print(f"[inbox] watchdog not installed — using on-demand polling. "
              f"(pip install watchdog for real-time detection)")


def _inbox_latest() -> str:
    p = _get_latest()
    if not p:
        return str(INBOX_DIR) if INBOX_DIR.exists() else ""
    return str(p)


def _inbox_read() -> str:
    p = _get_latest()
    if not p:
        INBOX_DIR.mkdir(parents=True, exist_ok=True)
        return (f"The inbox is empty, sir. Drop a file into "
                f"{INBOX_DIR} and ask again.")
    try:
        from tools.files import _file_summarize
        return _file_summarize(str(p))
    except registry.ToolError as e:
        return f"I found {p.name} in the inbox but couldn't read it, sir. ({e})"


registry.register("inbox_latest", _inbox_latest,
                  description="Return the path of the newest inbox file.")
registry.register("inbox_read", _inbox_read,
                  description="Summarize the newest file dropped into the inbox.")
