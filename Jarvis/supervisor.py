#!/usr/bin/env python3
"""
Jarvis Supervisor — Phase 1.

The Supervisor is the true process entrypoint. It owns all children and holds
every kill path. Its most important property: it can STOP, FORGET, and RELOAD
without the LLM being involved at all (CLAUDE.md hard rule #1).

Phase 1 children:
  - killswitch watcher  (daemon thread)
  - voice loop          (main thread)

Future phases add subprocess children (agent dispatch, tool router) here.

Run:
    python supervisor.py        (or: python jarvis_phase0.py)
    Then (separately) run killswitch.ahk in AutoHotkey v2 for hotkeys.
"""

import threading

import launcher
from killswitch import watch_killswitch
from voice import stt, tts, loop


def main() -> None:
    # --- hardware detection + role assignment ---
    gpus = launcher.detect_gpus()
    roles = launcher.assign_roles(gpus)
    print(f"GPUs: {gpus or 'none'}")
    print(f"Roles: {roles}")
    launcher.print_llm_pinning(roles, gpus)
    print()

    # --- build voice pieces (isolated factories; GPU-aware) ---
    speak = tts.make_speaker(roles["voice"])
    recorder = stt.make_recorder(roles["voice"])

    # --- start killswitch watcher (owns kill paths; never calls llm.think) ---
    ks_thread = threading.Thread(
        target=watch_killswitch,
        args=(speak,),
        daemon=True,
        name="killswitch-watcher",
    )
    ks_thread.start()
    print("[supervisor] Kill-switch watcher started. "
          "Run killswitch.ahk for hotkeys (Ctrl+Alt+Space = STOP, "
          "hold Ctrl+Alt+Shift+K 2s = FORGET).")
    print()

    # --- voice loop (main thread; Supervisor exits when this returns) ---
    with recorder:
        loop.run(recorder, speak)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nbye")
