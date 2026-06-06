"""
The turn loop: wake -> STT -> LLM -> TTS, one synchronous turn at a time.

Synchronous on purpose: we don't transcribe while we speak, so Jarvis can't
hear itself. The mic is also explicitly muted during TTS (CLAUDE.md rule #5).
Barge-in / streaming is a later phase.

Special commands are intercepted BEFORE reaching llm.think() so they never
route through the LLM (CLAUDE.md rule #1):
  "reload from journal" / "reload journal" → llm.reload_journal()
"""

from state import STOP
from brain import llm

# Phrases that trigger a journal reload (case-insensitive substring match).
_RELOAD_TRIGGERS = ("reload from journal", "reload journal", "reload the journal")


def _is_reload(text: str) -> bool:
    t = text.lower()
    return any(trigger in t for trigger in _RELOAD_TRIGGERS)


def run(recorder, speak, wake_word: str = "Hey Jarvis") -> None:
    print(f'Ready. Say "{wake_word}" then talk. Ctrl+C to quit.')
    while True:
        STOP.clear()
        user_text = recorder.text()                # blocks until speech after wake word
        if not user_text:
            continue
        print(f"You: {user_text}")
        if STOP.is_set():                          # STOP fired during capture
            continue

        # --- special commands (no LLM call — rule #1) ---
        if _is_reload(user_text):
            reply = llm.reload_journal()
            print(f"Jarvis: {reply}")
            recorder.set_microphone(False)
            try:
                speak(reply)
            finally:
                recorder.set_microphone(True)
            continue

        # --- normal turn ---
        reply = llm.think(user_text)
        print(f"Jarvis: {reply}")

        recorder.set_microphone(False)             # rule #5: deaf while talking
        try:
            speak(reply)
        finally:
            recorder.set_microphone(True)
