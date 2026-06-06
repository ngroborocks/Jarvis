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

# Append-only working-memory log. Gitignored; survives FORGET for "reload journal".
JOURNAL = "journal.md"
