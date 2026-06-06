# Jarvis

A local-first, voice-driven assistant. See `CLAUDE.md` for architecture and the
phase plan; `jarvis-build-spec.md` for the full design rationale.

## Phase 0 — Talk loop + GPU launcher

The foundation: an auto-detecting GPU launcher plus the **wake → STT → LLM → TTS**
voice loop. Say *"Hey Jarvis, what time is it?"* and hear an answer.

### Layout

```
supervisor.py      Supervisor — true entrypoint (Phase 1+)
launcher.py        GPU detect + role assignment utilities (imported by supervisor)
jarvis_phase0.py   thin shim so `python jarvis_phase0.py` still works
brain/llm.py       local LLM (Ollama) + persona + journal + reload
voice/stt.py       wake word + STT  (RealtimeSTT / openWakeWord)
voice/tts.py       TTS  (Kokoro)
voice/loop.py      the turn loop + mic-mute + reload-from-journal command
killswitch.py      kill-switch watcher (STOP / FORGET / RELOAD signals)
killswitch.ahk     AutoHotkey v2 global hotkeys (run alongside supervisor.py)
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
python jarvis_phase0.py      # or: python supervisor.py
```

On startup it prints the detected GPUs and assigned roles. Then say **"Hey Jarvis"**,
wait for it to listen, and talk. `Ctrl+C` to quit.

---

## Phase 1 — The brakes (Supervisor + kill switches + journal reload)

### What's new

The **Supervisor** (`supervisor.py`) is now the true process entrypoint. It owns
the kill-switch watcher thread and the voice loop. Kill paths never route through
the LLM — they work even if the model is busy or hung.

**`killswitch.ahk`** (AutoHotkey v2) registers two global hotkeys:

| Hotkey | Action |
|---|---|
| `Ctrl+Alt+Space` | **STOP** — cuts speech instantly, keeps all memory |
| Hold `Ctrl+Alt+Shift+K` for 2s | **FORGET-ALL** — wipes working memory only; journal and routines survive |

**"Reload from journal"** — say this phrase to recover from an accidental FORGET.
Jarvis reads `journal.md` back into working memory and confirms aloud.

### Running Phase 1

1. Start Jarvis as normal:
   ```powershell
   python jarvis_phase0.py
   ```

2. In a separate step, run the hotkey script (requires AutoHotkey v2 installed):
   ```powershell
   # Double-click killswitch.ahk, or:
   Start-Process "C:\Program Files\AutoHotkey\v2\AutoHotkey.exe" -ArgumentList "killswitch.ahk"
   ```
   The AHK script runs silently in the tray.

### Testing the kill switches

```powershell
# Test STOP (or just press Ctrl+Alt+Space while Jarvis is speaking):
"stop"   | Out-File -Append $env:TEMP\jarvis_signal.txt

# Test FORGET (or hold Ctrl+Alt+Shift+K for 2s):
"forget" | Out-File -Append $env:TEMP\jarvis_signal.txt

# Test RELOAD (or say "reload from journal"):
"reload" | Out-File -Append $env:TEMP\jarvis_signal.txt
```

After FORGET, say **"reload from journal"** → Jarvis confirms and context is restored.
Confirm that `journal.md` was never deleted by STOP or FORGET.

---

### Phase 0 — Flagged for hardware testing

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
