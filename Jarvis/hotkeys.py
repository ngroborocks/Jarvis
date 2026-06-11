"""
In-process global hotkeys — Phase 1 (replaces the fragile AHK→file chain).

Uses the `keyboard` library to register OS-level global hotkeys directly inside
the Jarvis process. A keypress calls the kill action immediately — no temp file,
no encoding/path/timing pitfalls. The hotkeys still satisfy CLAUDE.md rule #1:
the `keyboard` listener runs in its own thread, so STOP/FORGET/EXIT work even
while the LLM is busy (the LLM call is I/O-bound on Ollama and releases the GIL).

Hotkeys (F5-F8 block — F9/F11 freed so nothing dangerous sits on keys Neil
might hit by accident; the overlay uses F11 locally for fullscreen toggle):
  F5   → STOP    (cut speech / current task; keep memory)
  F6   → FORGET  (wipe working memory; journal survives)
  F7   → EXIT    (spoken shutdown)
  F8   → EXIT NOW (instant full shutdown from ANY application — like Ctrl+C;
                   silent, kills the overlay child too)

Callbacks that speak run on a short-lived thread so a spoken confirmation can't
block the listener from handling the next hotkey (e.g. EXIT during a FORGET).

The file watcher (killswitch.watch_killswitch) stays available as a fallback for
manual testing and for AHK if you ever want it.
"""

import threading
from typing import Callable

import keyboard

import killswitch


def _spawn(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True).start()


def start_hotkeys(speak: Callable[[str], None] | None = None) -> bool:
    """Register global hotkeys. Returns True on success, False if unavailable."""
    try:
        keyboard.add_hotkey("f5", killswitch.do_stop)
        keyboard.add_hotkey("f6", lambda: _spawn(killswitch.do_forget, speak))
        keyboard.add_hotkey("f7", lambda: _spawn(killswitch.do_exit, speak))
        keyboard.add_hotkey("f8", killswitch.do_exit_now)   # direct: must be instant
    except Exception as e:
        print(f"[hotkeys] could not register global hotkeys: {e}")
        return False
    print("[hotkeys] global hotkeys active — F5=STOP  F6=FORGET  "
          "F7=EXIT (spoken)  F8=EXIT NOW")
    return True
