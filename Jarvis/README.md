# Jarvis

A local-first, voice-driven assistant. See `CLAUDE.md` for architecture and the
phase plan; `jarvis-build-spec.md` for the full design rationale.

## Phase 0 — Talk loop + GPU launcher

The foundation: an auto-detecting GPU launcher plus the **wake → STT → LLM → TTS**
voice loop. Say *"Hey Jarvis, what time is it?"* and hear an answer.

### Layout

```
launcher.py        GPU detect + role assignment + main loop  (entrypoint)
jarvis_phase0.py   thin shim so `python jarvis_phase0.py` still works
brain/llm.py       local LLM (Ollama) + persona + journal
voice/stt.py       wake word + STT  (RealtimeSTT / openWakeWord)   [verify on hw]
voice/tts.py       TTS  (Kokoro)                                   [verify on hw]
voice/loop.py      the turn loop + mic-mute-while-speaking
killswitch.py      minimal STOP/FORGET file-watcher (Phase 1 replaces it)
state.py           shared STOP event + file paths
```

### Setup (Windows, Python 3.11)

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Also install, outside pip:
- **espeak-ng** — Kokoro's phonemizer backend (system binary).
- **Ollama** — https://ollama.com, then: `ollama pull llama3.1:8b`.
- For GPU: the CUDA build of `torch` for your card (https://pytorch.org).

### Run

```powershell
python jarvis_phase0.py      # or: python launcher.py
```

On startup it prints the detected GPUs and the assigned roles (1 card = shared;
2+ = biggest runs the LLM, smallest runs the voice stack). Then say **"Hey Jarvis"**,
wait for it to listen, and talk. `Ctrl+C` to quit.

### Kill switch (Phase 0 stand-in)

The real Supervisor + AutoHotkey hotkeys arrive in Phase 1. For now, trigger the
file-watcher by hand:

```powershell
"stop"   | Out-File -Append $env:TEMP\jarvis_signal.txt   # cut speech now
"forget" | Out-File -Append $env:TEMP\jarvis_signal.txt   # wipe working memory
```

### Flagged for hardware testing

The fast-moving voice libraries are isolated behind single factory functions and
should be confirmed on Mick's machine:
- **Wake word** (`voice/stt.py`): uses openWakeWord with the bundled *"hey jarvis"*
  model (`wakeword_backend="openwakeword"`, no Picovoice key). If detection is
  flaky, download the `hey_jarvis` `.onnx` and pass its path to `make_recorder`.
- **STT/TTS GPU placement**: `device`/`gpu_device_index` (STT) and Kokoro's
  `device=` (TTS) come from the role map; confirm they land on the intended card.
  Note: nvidia-smi seeing the card isn't enough — the voice stack needs the **CUDA
  build of torch**. With CPU-only torch it auto-falls back to CPU (prints a hint);
  install CUDA torch from https://pytorch.org for GPU speed.
- **LLM GPU pinning**: Ollama is a separate server — pin it by starting it with
  `CUDA_VISIBLE_DEVICES=<idx>` (the launcher prints the hint). Wiring this is a
  Phase-1 Supervisor job.
- **Whisper model size**: defaults to `small`; tune for latency vs accuracy.
