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

import os
import subprocess
import sys
import threading
import time
import urllib.request

import launcher
import killswitch
from killswitch import watch_killswitch
from hotkeys import start_hotkeys
from voice import stt, tts, loop
from agents import budget, config

# Rule #8 (self-modification protection), software layer. Re-exported from the
# single source of truth in security/paths.py so callers can do
# `from supervisor import is_protected_path` as the spec describes, while the
# logic stays defined once. ANY shell command, working directory, or file path
# Jarvis is about to act on must pass through these BEFORE execution — in
# particular before any subprocess.run(), os.system(), or shell tool call.
from security.paths import (          # noqa: F401  (re-exported for callers)
    PROTECTED_ROOT,
    is_protected_path,
    check_command_safety,
    assert_safe_workdir,
    assert_safe_file_op,
)


def _ensure_ollama() -> None:
    """
    Make sure the Ollama server is reachable before the voice loop starts —
    a dead Ollama once produced a hard ConnectionError mid-turn. If it's down,
    auto-start it from the known install path (override with OLLAMA_BIN in .env)
    and wait briefly for it to come up. Non-fatal either way: the loop now also
    survives a brain outage per-turn; this just makes the default path work.
    """
    url = "http://localhost:11434/api/version"

    def up(timeout: float = 1.5) -> bool:
        try:
            with urllib.request.urlopen(url, timeout=timeout):
                return True
        except Exception:
            return False

    if up():
        print("[brain] Ollama server: up")
        return
    exe = os.getenv("OLLAMA_BIN") or os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
    if not os.path.exists(exe):
        print(f"[brain] WARNING: Ollama is not running and {exe!r} not found — "
              f"chat turns will fail until you start it (set OLLAMA_BIN in .env).")
        return
    print("[brain] Ollama not running — starting it...")
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen([exe, "serve"], creationflags=flags,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"[brain] WARNING: couldn't start Ollama: {e}")
        return
    for _ in range(20):                       # up to ~10s for first bind
        time.sleep(0.5)
        if up():
            print("[brain] Ollama server: started")
            return
    print("[brain] WARNING: Ollama didn't come up within 10s — first chat "
          "turns may fail until it finishes starting.")


def _maybe_launch_overlay() -> "subprocess.Popen | None":
    """
    Optionally spawn the Phase 5 UI overlay as a SEPARATE process when
    JARVIS_UI is on (env: JARVIS_UI=on|1|true). Decoupled on purpose — if the
    overlay can't start or later crashes, the voice stack is unaffected (it only
    talks to the overlay through the state file in ui/state_bus.py).
    """
    flag = os.getenv("JARVIS_UI", "off").strip().lower()
    if flag not in ("on", "1", "true", "yes"):
        return None
    try:
        proc = subprocess.Popen([sys.executable, "-m", "ui.overlay"],
                                cwd=os.path.dirname(os.path.abspath(__file__)))
        killswitch.register_child(proc)        # F9/F11 must take the overlay down too
        print("[ui] overlay launched (JARVIS_UI on). ESC/Q in the window closes it.")
        return proc
    except Exception as e:
        print(f"[ui] overlay failed to launch (non-fatal): {e}")
        return None


def main() -> None:
    # --- hardware detection + role assignment ---
    gpus = launcher.detect_gpus()
    roles = launcher.assign_roles(gpus)
    print(f"GPUs: {gpus or 'none'}")
    print(f"Roles: {roles}")
    launcher.print_llm_pinning(roles, gpus)
    print()

    # --- local brain: make sure Ollama is up (auto-start if installed) ---
    _ensure_ollama()

    # --- agent dispatch status (Phase 2) ---
    if config.CLAUDE_AUTH_MODE == "api_key":
        auth_state = ("api_key: set" if config.ANTHROPIC_API_KEY
                      else "api_key: MISSING (dispatch disabled)")
    else:
        auth_state = "subscription (signed-in claude CLI)"
    print(f"[dispatch] Claude headless: model={config.CLAUDE_MODEL}, "
          f"bin={config.CLAUDE_BIN}, auth={auth_state}")
    print(f"[dispatch] Budget today: {budget.spent_today():.2f} / "
          f"{config.BUDGET_USD:.2f} USD"
          f"  (say 'Claude, <task>' to dispatch a job)")
    workdir_ok = not is_protected_path(config.CLAUDE_WORKDIR)
    print(f"[dispatch] Job workdir: {config.CLAUDE_WORKDIR} "
          f"({'OK — outside project' if workdir_ok else 'BLOCKED — inside Jarvis (rule #8)'})")
    print(f"[security] Rule #8 active — protected folder: {PROTECTED_ROOT}")

    # --- register Phase 3 tools + seed default routines ---
    from tools import bootstrap
    from routines import store as routine_store
    tool_names = bootstrap.register_all()
    seeded = routine_store.seed_defaults()
    print(f"[tools] registered: {', '.join(tool_names)}")
    print(f"[routines] {len(routine_store.load())} loaded"
          + (f" (seeded defaults: {', '.join(seeded)})" if seeded else ""))

    # --- start Phase 4B background services ---
    from tools.file_index import start_background_refresh
    from tools.inbox import start_inbox_watcher
    start_background_refresh()
    start_inbox_watcher()
    print("[files] background index + inbox watcher started")
    print()

    # --- optional UI overlay (Phase 5; separate process, decoupled) ---
    _maybe_launch_overlay()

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
    print("[supervisor] Kill paths ready: F5=STOP  F6=FORGET  F7=EXIT spoken  "
          "F8=EXIT NOW (instant, any window). Signal-file watcher also "
          "running as a fallback.")
    print()

    # --- voice loop (main thread; Supervisor exits when this returns) ---
    with recorder:
        loop.run(recorder, speak)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nbye")
