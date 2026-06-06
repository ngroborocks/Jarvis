# Jarvis — Session Handoff

_Last updated: 2026-06-06. Read this at the start of any new session before touching code._

---

## Goal

Build a local-first, always-on voice assistant for Neil (neilgupta999@gmail.com) that:
- Runs on his Windows gaming rig (RTX 4070 Ti, 12 GB VRAM)
- Wakes on "Hey Jarvis", talks back in a British voice (Kokoro `bm_george`)
- Addresses Neil as "sir" (occasionally "Neil" for emphasis)
- Can be killed instantly via hotkey — kill paths NEVER route through the LLM
- Dispatches heavy coding jobs to Claude Code headless (Phase 2+)
- Eventually has a full-screen cyan-on-black UI overlay (Phase 5)

---

## Environment

| Thing | Value |
|---|---|
| Project root (git) | `C:\Users\NEILG\Desktop\Jarvis\` |
| Code lives in | `C:\Users\NEILG\Desktop\Jarvis\Jarvis\` |
| Python venv | `Jarvis\.venv\` — Python **3.11** (must be 3.11; openWakeWord breaks on 3.13+) |
| Activate venv | `.venv\Scripts\activate` (run from inside `Jarvis\Jarvis\`) |
| Run Jarvis | `python jarvis_phase0.py` or `python supervisor.py` |
| Run AHK | Double-click `killswitch.ahk` (needs AutoHotkey v2 installed) |
| Ollama | Running at `localhost:11434`; `llama3.1:8b` is pulled |
| GPU | RTX 4070 Ti — **torch is CPU-only right now** (CUDA torch not yet installed) |
| Git identity | name: Neil Gupta, email: neilgupta999@gmail.com |

---

## Current code state

### Phase 0 — COMPLETE + committed (`94621e5`)
Wake → STT → LLM → TTS loop. GPU auto-detect launcher. Modular layout.

### Phase 1 Part A — CODED, awaiting hardware test
All files compile clean. Not yet committed. Test checklist in README.md Phase 1 section.

Key files changed/added in Phase 1:

| File | What changed |
|---|---|
| `supervisor.py` | **New.** True entrypoint. Owns killswitch thread + voice loop. |
| `killswitch.ahk` | **New.** AHK v2. Ctrl+Alt+Space = STOP. Hold Ctrl+Alt+Shift+K 2s = FORGET. |
| `killswitch.py` | Upgraded. Added `reload` signal. Accepts `speak` ref for audio confirmation. |
| `brain/llm.py` | Added `reload_journal()` — reads journal.md back into messages, no LLM call. |
| `voice/loop.py` | Added reload phrase detection before `llm.think()` (rule #1 safe). |
| `launcher.py` | Stripped to pure GPU utility module (no main, no voice imports). |
| `jarvis_phase0.py` | Shim now imports from `supervisor` instead of `launcher`. |
| `CLAUDE.md` | Updated Phase 5 with full UI overlay spec. |
| `README.md` | Added Phase 1 run/test section. |

### Phase 1 Part B — NOT STARTED
Follow-up window: after Jarvis speaks, hot-mic for 5 seconds so Neil can reply without
saying the wake word again. Configurable `FOLLOW_UP_TIMEOUT = 5.0` in `voice/loop.py`.
**Flagged**: exact RealtimeSTT API for bypassing wake word temporarily needs verification
on hardware — isolate in a single `listen_for_followup()` helper.

### Phase 2–5 — not started

---

## What failed / hard-won fixes

### Phase 0 bugs fixed during testing
1. **Wake word backend** — bare `wake_words="jarvis"` implies Porcupine (now needs a
   paid API key). Fixed: `wakeword_backend="openwakeword"` with bundled `hey_jarvis` model.
2. **CUDA crash** — nvidia-smi sees the 4070 Ti but torch was CPU-only. Fixed: `voice/gpu.py`
   `resolve_device()` checks `torch.cuda.is_available()` and falls back to CPU with a hint.
3. **DNS failure for huggingface.co** — router DNS returned SERVFAIL. Fixed: switched
   Ethernet adapter (InterfaceIndex 9) to Cloudflare `1.1.1.1` / Google `8.8.8.8`.
4. **Missing packages** — newer RealtimeSTT doesn't bundle faster-whisper or silero-vad.
   Fixed: `pip install faster-whisper silero-vad` (added to `requirements.txt`).
5. **Silero VAD interactive prompt** — torch.hub asked "trust this repo?" and got garbage
   input. Fixed: `pip install silero-vad` provides the model as a package, bypassing the prompt.

### Phase 0 — still pending
- **CUDA torch not installed** — voice stack runs on CPU (slow but functional). To get
  GPU speed: `pip install torch --index-url https://download.pytorch.org/whl/cu124`
  (or current CUDA version from pytorch.org). After install, `resolve_device()` will
  automatically use the 4070 Ti.
- **cpython-314 pyc files** — someone ran code under Python 3.14 at some point. The venv
  is 3.11; make sure you activate it before running.

---

## Architecture (current)

```
jarvis_phase0.py        thin shim
    └── supervisor.py   owns all children + kill paths (Phase 1+)
            ├── [thread] killswitch.py    polls signal file; STOP/FORGET/RELOAD
            └── [main]   voice/loop.py   wake → STT → LLM → TTS
                    ├── voice/stt.py     RealtimeSTT + openWakeWord
                    ├── brain/llm.py     Ollama client + journal
                    └── voice/tts.py     Kokoro British TTS

state.py                shared STOP event + SIGNAL/JOURNAL paths
launcher.py             GPU detect + role assign (pure utilities, no side-effects)
voice/gpu.py            torch.cuda.is_available() gate for device selection
killswitch.ahk          OS-level hotkeys → writes signal file
```

---

## Next steps (in order)

1. **Hardware-test Phase 1 Part A** (Neil runs it):
   - `python jarvis_phase0.py` → confirm supervisor starts, AHK hint prints
   - Double-click `killswitch.ahk`
   - Press Ctrl+Alt+Space mid-speech → speech cuts
   - Hold Ctrl+Alt+Shift+K 2s → hears "Working memory wiped, sir..."
   - Say "reload from journal" → hears "Journal reloaded, sir."
   - Confirm `journal.md` still exists after both operations

2. **If Part A passes → commit it**, then code **Phase 1 Part B** (follow-up window).

3. **Install CUDA torch** for GPU speed (independent of phases, can do anytime):
   ```powershell
   .venv\Scripts\activate
   pip install torch --index-url https://download.pytorch.org/whl/cu124
   ```

4. **Phase 2** when Phase 1 is fully confirmed: Claude dispatch headless + notify-on-done
   + budget cap. Needs `.env` with Anthropic API key.

---

## Hard rules (never violate — from CLAUDE.md)

1. Kill paths never route through the LLM.
2. Never send mouse/keyboard input into Valorant (Vanguard anti-cheat).
3. Never commit secrets — API keys in `.env` (gitignored).
4. Don't trust memory for RealtimeSTT / Kokoro APIs — verify or isolate + flag.
5. Mute mic while TTS plays (already done via `recorder.set_microphone(False/True)`).
6. Web search is gated — never in default toolset.
7. Plan before coding; commit when a phase works; stop after each phase.
