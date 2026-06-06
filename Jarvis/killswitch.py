r"""
Minimal kill-switch watcher for Phase 0.

Polls a signal file that an external hotkey writer (Phase 1's killswitch.ahk)
appends to. Deliberately dumb and LLM-free (CLAUDE.md hard rule #1): even if the
model is hung, setting STOP / wiping working memory still works.

Phase 1 replaces this with the real privileged Supervisor + AutoHotkey hotkeys.
For now you can trigger it by hand, e.g. (PowerShell):
    "stop"   | Out-File -Append $env:TEMP\jarvis_signal.txt
    "forget" | Out-File -Append $env:TEMP\jarvis_signal.txt
"""

import os
import time

from state import STOP, SIGNAL
from brain import llm


def watch_killswitch() -> None:
    """Poll the signal file. 'stop' -> interrupt; 'forget' -> wipe working memory."""
    while True:
        if os.path.exists(SIGNAL):
            with open(SIGNAL, encoding="utf-8") as f:
                cmd = (f.read().strip().splitlines()[-1:] or [""])[0]
            os.remove(SIGNAL)
            if cmd == "stop":
                STOP.set()
                print("[killswitch] STOP")
            elif cmd == "forget":
                llm.forget()       # wipe conversation only; journal survives for reload
                print("[killswitch] FORGET-ALL (journal kept; say 'reload journal')")
        time.sleep(0.1)
