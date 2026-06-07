"""
Shared runtime state for Phase 0.

Kept tiny and dependency-free so every module (brain, voice, killswitch) can
import it without circular imports. Phase 1's Supervisor will own most of this.
"""

import os
import tempfile
import threading

# STOP is set by the kill-switch watcher and checked between/within pipeline
# stages so a reply or speech can be cut mid-flight. (CLAUDE.md hard rule #1:
# the kill path never routes through the LLM — here it's just an Event.)
STOP = threading.Event()

# IPC file the AutoHotkey kill-switch will write to (Phase 1 wires the real .ahk).
SIGNAL = os.path.join(tempfile.gettempdir(), "jarvis_signal.txt")

# Code directory (this file's folder) — anchor for runtime state files so they
# don't move with the current working directory. PowerShell defaults its CWD to
# the git root (...\Jarvis\) while the code lives one level deeper (...\Jarvis\Jarvis\),
# so a relative path would otherwise split state across two locations.
_CODE_DIR = os.path.dirname(os.path.abspath(__file__))

# Append-only working-memory log. Gitignored; survives FORGET for "reload journal".
JOURNAL = os.path.join(_CODE_DIR, "journal.md")
