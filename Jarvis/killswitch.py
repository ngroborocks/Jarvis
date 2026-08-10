r"""
Kill-switch watcher — Phase 1.

Polls the signal file that killswitch.ahk writes to. Deliberately dumb and
LLM-free (CLAUDE.md hard rule #1): even if the model is busy or hung, STOP,
FORGET, and RELOAD all work because they never call llm.think().

Signals (one per line, last line wins if multiple are queued):
  stop    → set STOP event (cuts speech + task; keeps memory)
  forget  → wipe working memory; journal survives for reload
  reload  → reload journal.md back into working memory
  exit    → immediately terminate the entire Jarvis process

The Supervisor starts this as a daemon thread and passes in the speak()
function so confirmations are spoken aloud. Pass speak=None to disable audio
(useful in tests or early startup before TTS is ready).

Trigger manually (PowerShell, for testing without AHK):
    "stop"   | Out-File -Append $env:TEMP\jarvis_signal.txt
    "forget" | Out-File -Append $env:TEMP\jarvis_signal.txt
    "reload" | Out-File -Append $env:TEMP\jarvis_signal.txt
    "exit"   | Out-File -Append $env:TEMP\jarvis_signal.txt
"""

import os
import sys
import time
from typing import Callable

from state import STOP, SIGNAL
from brain import llm


def _read_signal() -> str:
    """
    Return the last signal line, tolerant of encoding.

    PowerShell's `Out-File` writes UTF-16LE + BOM by default while AHK's
    FileAppend writes UTF-8. Decode defensively (strip BOM, handle UTF-16's
    interleaved null bytes) so BOTH the real hotkeys and manual testing work —
    this was the cause of "the kill switch isn't working".
    """
    with open(SIGNAL, "rb") as f:
        raw = f.read()
    if b"\x00" in raw:                       # UTF-16: ASCII bytes are \x00-interleaved
        text = raw.decode("utf-16", errors="ignore")
    else:
        text = raw.decode("utf-8-sig", errors="ignore")
    text = text.replace("﻿", "").strip()
    lines = text.splitlines()
    return lines[-1].strip().lower() if lines else ""


# --- Kill actions (single source of truth; called by BOTH the file watcher and
# the in-process hotkeys in hotkeys.py). None of these call llm.think() — rule #1.

# Child processes (e.g. the UI overlay) that must die with us on EXIT —
# os._exit() only kills THIS process, so children are terminated first.
_children: list = []


def register_child(proc) -> None:
    """Register a subprocess.Popen to be terminated on any EXIT path."""
    _children.append(proc)


def _kill_children() -> None:
    for p in _children:
        try:
            p.terminate()
        except Exception:
            pass


def do_stop() -> None:
    STOP.set()
    # Phase 6 spec: STOP also pauses any background learning run (it resumes
    # from its checkpoint via "resume learning"). Lazy + best-effort so the
    # kill path never gains a hard dependency.
    try:
        from learning import researcher
        researcher.pause_all()
    except Exception:
        pass
    print("[kill] STOP")


def do_exit_now() -> None:
    """F8: instant full shutdown from anywhere — like Ctrl+C in the console.
    No speech, no cleanup negotiation; children die, then the process."""
    print("[kill] F8 — instant shutdown")
    _kill_children()
    os._exit(0)


def do_forget(speak: Callable[[str], None] | None = None) -> None:
    llm.forget()
    print("[kill] FORGET-ALL (journal kept)")
    if speak:
        speak("Working memory wiped, sir. Say reload from journal to recover.")


def do_reload(speak: Callable[[str], None] | None = None) -> None:
    msg = llm.reload_journal()
    print(f"[kill] RELOAD → {msg}")
    if speak:
        speak(msg)


def do_exit(speak: Callable[[str], None] | None = None) -> None:
    print("[kill] EXIT — shutting down")
    if speak:
        speak("Shutting down, sir.")
    _kill_children()
    os._exit(0)                  # hard kill: terminates all threads instantly


def watch_killswitch(speak: Callable[[str], None] | None = None) -> None:
    """Poll the signal file. Never calls llm.think() — rule #1."""
    print(f"[killswitch] watcher running, polling: {SIGNAL}")
    actions = {"stop": lambda: do_stop(), "forget": lambda: do_forget(speak),
               "reload": lambda: do_reload(speak), "exit": lambda: do_exit(speak)}
    while True:
        try:
            if os.path.exists(SIGNAL):
                try:
                    cmd = _read_signal()
                except OSError:
                    time.sleep(0.1)          # mid-write race; try again next tick
                    continue
                os.remove(SIGNAL)
                print(f"[killswitch] received: {cmd!r}")
                action = actions.get(cmd)
                if action:
                    action()
                else:
                    print(f"[killswitch] unknown signal ignored: {cmd!r}")

        except Exception as e:
            print(f"[killswitch] ERROR: {e}")

        time.sleep(0.1)
