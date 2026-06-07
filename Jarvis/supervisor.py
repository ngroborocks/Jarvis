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
from hotkeys import start_hotkeys
from voice import stt, tts, loop
from agents import budget, config


def main() -> None:
    # --- hardware detection + role assignment ---
    gpus = launcher.detect_gpus()
    roles = launcher.assign_roles(gpus)
    print(f"GPUs: {gpus or 'none'}")
    print(f"Roles: {roles}")
    launcher.print_llm_pinning(roles, gpus)
    print()

    # --- agent dispatch status (Phase 2) ---
    key_state = "set" if config.ANTHROPIC_API_KEY else "MISSING (dispatch disabled)"
    print(f"[dispatch] Claude headless: model={config.CLAUDE_MODEL}, "
          f"API key={key_state}")
    print(f"[dispatch] Budget today: {budget.spent_today():.2f} / "
          f"{config.BUDGET_USD:.2f} USD"
          f"  (say 'Claude, <task>' to dispatch a job)")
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

    # --- in-process global hotkeys (primary kill path; no AHK needed) ---
    start_hotkeys(speak)
    print("[supervisor] Kill paths ready: F9=STOP  F10=FORGET  F11=EXIT "
          "(work in any window). Signal-file watcher also running as a fallback.")
    print()

    # --- voice loop (main thread; Supervisor exits when this returns) ---
    with recorder:
        loop.run(recorder, speak)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nbye")
