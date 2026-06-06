"""
The turn loop: wake -> STT -> LLM -> TTS, one synchronous turn at a time.

Synchronous on purpose for Phase 0: we don't transcribe while we speak, so
Jarvis can't hear itself. We ALSO explicitly mute the mic during TTS
(CLAUDE.md hard rule #5) because RealtimeSTT keeps a background capture thread -
the synchronous structure alone isn't enough to guarantee the wake word won't
fire on Jarvis's own voice. Barge-in / streaming is a later phase.
"""

from state import STOP
from brain import llm


def run(recorder, speak, wake_word: str = "Hey Jarvis") -> None:
    print(f'Ready. Say "{wake_word}" then talk. Ctrl+C to quit.')
    while True:
        STOP.clear()
        user_text = recorder.text()                # blocks until you finish talking
        if not user_text:
            continue
        print(f"You: {user_text}")
        if STOP.is_set():                          # STOP fired during capture
            continue

        reply = llm.think(user_text)
        print(f"Jarvis: {reply}")

        recorder.set_microphone(False)             # rule #5: deaf while talking
        try:
            speak(reply)
        finally:
            recorder.set_microphone(True)
