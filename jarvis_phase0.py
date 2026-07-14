#!/usr/bin/env python3
"""
Jarvis - Phase 0 starter
========================
wake word -> speech-to-text -> local LLM -> speech, plus auto-detecting GPU
role assignment and a file-based kill-switch watcher.

This is a SCAFFOLD to build from, not turnkey. Library APIs (especially TTS)
move fast - verify calls against current docs. Each piece is isolated behind a
function so you can swap engines without touching the rest.

Setup:
    python -m venv .venv && source .venv/bin/activate   # Win: .venv\\Scripts\\activate
    pip install RealtimeSTT ollama sounddevice numpy kokoro
    # install Ollama (ollama.com), then:  ollama pull llama3.1:8b

Run:
    python jarvis_phase0.py
    -> say "Hey Jarvis", then talk. Ctrl+C to quit.
"""

import os
import subprocess
import threading
import tempfile
import time

import ollama

# ---------------------------------------------------------------------------
# config / persona
# ---------------------------------------------------------------------------
MODEL = "llama3.1:8b"
WAKE_WORD = "jarvis"
PERSONA = (
    "You are Jarvis, a concise local voice assistant for Mick. "
    "Keep replies short and speakable - no markdown, no lists, no emojis."
)
JOURNAL = "journal.md"                       # working-memory log (see spec sec.7)
SIGNAL = os.path.join(tempfile.gettempdir(), "jarvis_signal.txt")  # killswitch IPC

STOP = threading.Event()         # set by STOP switch -> interrupt current action
messages = [{"role": "system", "content": PERSONA}]   # working memory (in RAM)


# ---------------------------------------------------------------------------
# 1. GPU detection + role assignment  (your "adapt to 1/2/3 cards" requirement)
# ---------------------------------------------------------------------------
def detect_gpus():
    """Return [(index, name, vram_mb), ...] via nvidia-smi (empty if none)."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,name,memory.total",
             "--format=csv,noheader,nounits"],
            text=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        idx, name, vram = [x.strip() for x in line.split(",")]
        gpus.append((int(idx), name, int(vram)))
    return gpus


def assign_roles(gpus):
    """Pick which card runs the LLM and which runs the voice stack."""
    if not gpus:
        return {"llm": "cpu", "voice": "cpu", "note": "no GPU - CPU only"}
    if len(gpus) == 1:
        i = gpus[0][0]
        return {"llm": i, "voice": i, "note": "single GPU, shared"}
    # 2+ cards: biggest = LLM brain, smallest = voice stack (avoids bottlenecking
    # the fast card on the slow one - see spec sec.2)
    biggest = max(gpus, key=lambda g: g[2])[0]
    smallest = min(gpus, key=lambda g: g[2])[0]
    return {"llm": biggest, "voice": smallest,
            "note": "LLM on biggest card, voice on smallest"}


# ---------------------------------------------------------------------------
# 2. brain  (local LLM via Ollama) + journaling
# ---------------------------------------------------------------------------
def think(user_text):
    """Send working memory to the local model, return the reply, journal it."""
    messages.append({"role": "user", "content": user_text})
    reply = ollama.chat(model=MODEL, messages=messages)["message"]["content"]
    messages.append({"role": "assistant", "content": reply})
    with open(JOURNAL, "a", encoding="utf-8") as f:        # append-only journal
        f.write(f"- **You:** {user_text}\n- **Jarvis:** {reply}\n\n")
    return reply


# ---------------------------------------------------------------------------
# 3. mouth  (TTS).  Swap freely - Kokoro shown, Piper fallback in comments.
# ---------------------------------------------------------------------------
def make_speaker(device):
    """Build a speak(text) function. Verify Kokoro API against current docs."""
    import numpy as np
    import sounddevice as sd
    from kokoro import KPipeline
    pipe = KPipeline(lang_code="a")          # 'a' = American English
    voice = "af_heart"                        # pick from Kokoro's voice list

    def speak(text):
        for _, _, audio in pipe(text, voice=voice):
            if STOP.is_set():                 # STOP cuts speech mid-sentence
                sd.stop()
                break
            sd.play(np.asarray(audio), 24000)
            sd.wait()
    return speak

    # --- Piper fallback (dead simple, no GPU): ---
    # def speak(text):
    #     subprocess.run(["piper", "--model", "en_US-amy-medium.onnx",
    #                     "--output_file", "out.wav"], input=text, text=True)
    #     # then play out.wav with sounddevice / winsound


# ---------------------------------------------------------------------------
# 4. kill-switch watcher  (reads the file the AutoHotkey script writes)
# ---------------------------------------------------------------------------
def watch_killswitch():
    """Poll the signal file. 'stop' -> interrupt; 'forget' -> wipe working mem."""
    while True:
        if os.path.exists(SIGNAL):
            cmd = open(SIGNAL).read().strip().splitlines()[-1:] or [""]
            os.remove(SIGNAL)
            if cmd[0] == "stop":
                STOP.set()
                print("[killswitch] STOP")
            elif cmd[0] == "forget":
                # wipe conversation only - journal file survives for reload
                del messages[1:]
                print("[killswitch] FORGET-ALL (journal kept; say 'reload journal')")
        time.sleep(0.1)


# ---------------------------------------------------------------------------
# 5. main loop  (synchronous, so the mic isn't listening while it speaks ->
#    no hearing-itself problem; for streaming you'd mute explicitly)
# ---------------------------------------------------------------------------
def main():
    gpus = detect_gpus()
    roles = assign_roles(gpus)
    print(f"GPUs: {gpus or 'none'}")
    print(f"Roles: {roles}\n")

    threading.Thread(target=watch_killswitch, daemon=True).start()
    speak = make_speaker(roles["voice"])

    from RealtimeSTT import AudioToTextRecorder       # VAD + wake word + whisper
    with AudioToTextRecorder(
        wake_words=WAKE_WORD,
        post_speech_silence_duration=0.8,  # seconds of silence before cut-off (default 0.2 is too aggressive)
        silero_sensitivity=0.4,            # lower = needs clearer speech end signal before stopping
    ) as recorder:
        print(f'Ready. Say "{WAKE_WORD}" then talk. Ctrl+C to quit.')
        while True:
            STOP.clear()
            user_text = recorder.text()                # blocks until you finish
            if not user_text:
                continue
            print(f"You: {user_text}")
            if STOP.is_set():
                continue
            reply = think(user_text)
            print(f"Jarvis: {reply}")
            speak(reply)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nbye")
