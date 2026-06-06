#!/usr/bin/env python3
"""
Jarvis - Phase 0 entrypoint (thin shim).

The original single-file scaffold has been split into the modular layout from
CLAUDE.md so Phase 1's Supervisor can import the pieces:

    launcher.py     GPU detect + role assignment + main loop
    brain/llm.py    local LLM (Ollama) + persona + journal
    voice/stt.py    wake word + speech-to-text (RealtimeSTT / openWakeWord)
    voice/tts.py    text-to-speech (Kokoro)
    voice/loop.py   the wake -> STT -> LLM -> TTS turn loop
    killswitch.py   minimal STOP/FORGET file-watcher (Phase 1 replaces it)

This file is kept only so `python jarvis_phase0.py` still runs. See README.md.
"""

from launcher import main

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nbye")
