r"""
Kill-switch watcher — Phase 1.

Polls the signal file that killswitch.ahk writes to. Deliberately dumb and
LLM-free (CLAUDE.md hard rule #1): even if the model is busy or hung, STOP,
FORGET, and RELOAD all work because they never call llm.think().

Signals (one per line, last line wins if multiple are queued):
  stop    → set STOP event (cuts speech + task; keeps memory)
  forget  → wipe working memory; journal survives for reload
  reload  → reload journal.md back into working memory

The Supervisor starts this as a daemon thread and passes in the speak()
function so confirmations are spoken aloud. Pass speak=None to disable audio
(useful in tests or early startup before TTS is ready).

Trigger manually (PowerShell, for testing without AHK):
    "stop"   | Out-File -Append $env:TEMP\jarvis_signal.txt
    "forget" | Out-File -Append $env:TEMP\jarvis_signal.txt
    "reload" | Out-File -Append $env:TEMP\jarvis_signal.txt
"""

import os
import time
from typing import Callable

from state import STOP, SIGNAL
from brain import llm


def watch_killswitch(speak: Callable[[str], None] | None = None) -> None:
    """Poll the signal file. Never calls llm.think() — rule #1."""
    while True:
        if os.path.exists(SIGNAL):
            with open(SIGNAL, encoding="utf-8") as f:
                cmd = (f.read().strip().splitlines()[-1:] or [""])[0]
            os.remove(SIGNAL)

            if cmd == "stop":
                STOP.set()
                print("[killswitch] STOP")

            elif cmd == "forget":
                llm.forget()
                print("[killswitch] FORGET-ALL (journal kept)")
                if speak:
                    speak("Working memory wiped, sir. Say reload from journal to recover.")

            elif cmd == "reload":
                msg = llm.reload_journal()
                print(f"[killswitch] RELOAD → {msg}")
                if speak:
                    speak(msg)

        time.sleep(0.1)
