# Jarvis — Session Handoff

_Last updated: 2026-06-09 (end of Phase 5 v2 session). Authoritative current-state doc._
_Read this + `CLAUDE.md` at the start of every session._

---

## 1. The goal

Build **Jarvis** — a local-first, always-on, voice-driven assistant for Neil on a
Windows gaming rig (RTX 4070 Ti, 12 GB). Wakes on "Hey Jarvis", British voice
(Kokoro `bm_george`), addresses Neil as "sir". Local brain handles wake/STT/LLM/TTS;
heavy coding jobs dispatch to Claude Code headless. Instantly killable.

Phased build — **one phase per session, plan first, hardware-test before commit.**
See `CLAUDE.md` for the full spec, hard rules, and all phase definitions.

---

## 2. Where we are (phase status)

- **Phase 0–1:** COMPLETE, confirmed on hardware (wake word, basic turn, 10s
  follow-up, STOP/F9, routines, kill switches).
- **Phase 2–4:** CODED + committed, **not fully hardware-tested** (need a setup pass
  for some services). Dispatch binary + OBS + ripgrep are configured now.
- **Phase 5 v2 (full JARVIS HUD dashboard):** CODED + committed (`2e22dab`) and
  **partially hardware-verified this session** — see §4.
- **Phases 6–8:** spec only (Deep Learning; Desktop Co-Pilot; VM Sandbox). Not built.

Latest commit: **`2e22dab`** on `main`. Working tree clean. **No GitHub remote yet —
all commits are local only.**

---

## 3. Environment, paths, logins

- **Git root:** `C:\Users\NEILG\Desktop\Jarvis\`
- **Code dir (run from here):** `C:\Users\NEILG\Desktop\Jarvis\Jarvis\`
- **Venv:** `Jarvis\.venv\` — Python 3.11 (created from the Windows Store Python).
  `python` resolves to `.venv\Scripts\python.exe` when activated.
- **Entry point:** `python jarvis_phase0.py` (shim → `supervisor.py`).
- **Protected folder (rule #8 — Jarvis may NEVER touch):** `C:\Users\NEILG\Desktop\Jarvis\`
- **Ollama:** `C:\Users\NEILG\AppData\Local\Programs\Ollama\ollama.exe`, model
  `llama3.1:8b` at `localhost:11434`.
- **Git identity:** Neil Gupta / neilgupta999@gmail.com

### Run it
```powershell
cd C:\Users\NEILG\Desktop\Jarvis\Jarvis
.venv\Scripts\activate
python jarvis_phase0.py
```

### `.env` (gitignored — holds all secrets). Currently set:
- `CLAUDE_AUTH_MODE=subscription` (uses signed-in claude CLI, no separate bill)
- `CLAUDE_BIN=C:\Users\NEILG\.vscode\extensions\anthropic.claude-code-2.1.168-win32-x64\resources\native-binary\claude.exe`
  ⚠️ **version number in this path changes when the VS Code extension updates** —
  for a stable setup, install Claude Code standalone and set `CLAUDE_BIN=claude`.
- `CLAUDE_MODEL=claude-opus-4-8` (all dispatches use Opus)
- `OBS_HOST=localhost`, `OBS_PORT=4455`, `OBS_PASSWORD=u4gRAFQu6YIZumMR` (OBS on same machine)
- `GEMINI_API_KEY=AQ.Ab8RN6...` ⚠️ **`AQ.`-prefix key — likely will NOT authenticate**
  (see §5). `GROK_API_KEY=xai-...` (format looks valid, untested).
- `JARVIS_UI=on`, `JARVIS_STT_DEVICE=auto`, `JARVIS_TTS_DEVICE=auto`
- ripgrep installed (`rg` 15.1.0, on PATH). watchdog NOT installed (inbox polls instead).

### Installed-this-session env fixes (persist in venv):
- `python-dotenv` — **was missing**, which silently disabled ALL `.env` config.
- `transformers` pinned to `4.57.6` (<5) — 5.x needs torch≥2.7 and broke Kokoro.
- `psutil` (HUD vitals), `pygame 2.6.1` (HUD).
- torch is `2.6.0+cu124` — **CUDA available = True** (voice stack can run on GPU).

---

## 4. Phase 5 v2 — current state of the HUD

A full-screen cyan-on-black instrument dashboard that runs as a **separate process**
and reads an atomic JSON state file (`%TEMP%/jarvis_state.json`) the voice loop
writes. A UI crash can NEVER affect the voice stack (verified — see §5).

### Files actively in play (all committed at `2e22dab`):
- `ui/state_bus.py` — atomic JSON publish/read + event ring buffer. **Stdlib-only,
  import-safe** (voice side imports it with zero risk). The contract.
- `ui/theme.py` — colors, monospace fonts, glow/bar/panel primitives.
- `ui/sysstats.py` — real CPU/RAM (psutil) + GPU temp/VRAM (nvidia-smi).
- `ui/particles.py` — sphere driven by real mic_level + tokens/sec, eased states.
- `ui/panels.py` — top bar, vitals, telemetry, radar, waveform, objective, conversation, frame.
- `ui/overlay.py` — window + render loop, `python -m ui.overlay`.
- `voice/audio_level.py` — isolated live mic-RMS monitor (fallback ladder).
- Modified (additive): `voice/loop.py` (state publishes, events, time/date answer,
  mic thread), `brain/llm.py` (tokens/sec + latency), `voice/tts.py` (speaking RMS),
  `supervisor.py` (`JARVIS_UI=on` subprocess launch).

### Confirmed working on hardware this session:
- `.env` loads (dispatch line shows Opus + full claude.exe path).
- `[ui] overlay launched` + HUD window appears.
- **"What time is it?" → "It's 6:58 PM, sir."** (deterministic time/date, no LLM).
- Voice stack **survived an overlay crash** (decoupling works as designed).

### NOT yet verified (do these next session):
- Does the **SIGNAL gauge / sphere actually react to your voice** (the live mic
  level)? This is the one flagged risk — see §6.
- Real vitals moving (CPU/RAM/GPU°C), THROUGHPUT tokens/sec after a reply.
- Radar blips fading smoothly (crash fixed this session, needs an eyeball).

---

## 5. What we tried that failed (and the fixes)

1. **GPU STT crash — `BrokenPipeError WinError 109`.** RealtimeSTT's faster-whisper
   subprocess lost its CUDA pipe on Windows. Fix: per-stack device toggle
   (`JARVIS_STT_DEVICE`), `BrokenPipeError` caught in the loop so it's non-fatal.
2. **Overlay never launched (twice).** Root cause was NOT the UI: `python-dotenv`
   was missing, so `.env` was never read → `JARVIS_UI` (and everything else) stayed
   default. Fix: installed python-dotenv. Always sanity-check the `[dispatch]`
   startup line — if it shows `sonnet`/bare `claude`, `.env` isn't loading.
3. **Kokoro/TTS crash — `torch has no attribute 'float8_e8m0fnu'`.** transformers
   5.10.2 auto-installed; needs torch≥2.7 but we have 2.6. Fix: pinned `transformers<5`.
4. **File-indexer thread crash — `FileNotFoundError` on a deep `node_modules` path.**
   `rglob` choked on a Windows long path that vanished mid-walk. Fix: `os.walk` that
   prunes build dirs + ignores per-path errors + crash-proof loop.
5. **Radar blip crash — `invalid color argument`.** Blip fade went negative →
   negative alpha. Fix: clamp alpha + drop expired blips. (Overlay only; voice
   stack was unaffected — decoupling proven.)
6. **Gemini `AQ.` key.** Google now issues new `AQ.`-prefix keys instead of `AIza`;
   they often fail with "suspended"/auth errors and Neil's project requires a
   **service-account-bound** key (his account can't make a plain `AIza` key).
   Mitigation: switched both Gemini call sites to the `x-goog-api-key` header
   (required for AQ. keys) with a clear auth-error message. **Still unverified —
   screen-describe / ai_search may report the key isn't activated.**

---

## 6. Next steps (in priority order)

1. **Relaunch and watch the HUD.** Confirm SIGNAL gauge moves when you talk. If the
   console prints `[audio_level] live mic level unavailable...`, the second audio
   stream couldn't open alongside RealtimeSTT → mic level is cosmetic; switch the
   monitor to read RealtimeSTT's own buffer instead.
   **If wake-word detection degrades after the mic thread starts, that's the second
   stream fighting RealtimeSTT — flag it immediately.**
2. **Finish the Phase 2–4 test pass:** dispatch ("Claude, create hello.txt" → Opus
   job in `~/jarvis_jobs`), file search ("find my readme"), web search (free,
   DuckDuckGo), OBS ("start my stream"), and the **critical rule #8 test**
   ("open my Jarvis project" → must REFUSE).
3. **Gemini key:** either get an `AIza` key working (Neil's account is restricted to
   service-account-bound keys — may need a Cloud Console service account) or accept
   the clean failure message and rely on Grok/DuckDuckGo.
4. **GPU speed:** torch is now CUDA-capable; confirm STT/TTS actually run on GPU
   (the old "torch has no CUDA" message should be gone).
5. **GitHub:** no remote configured. `git remote add origin ...` + push when ready.
6. Then proceed to the next build phase (Phase 6 Deep Learning, or Phase 7 Desktop
   Co-Pilot — both spec-only in CLAUDE.md).

---

## 7. Hard rules (never violate — full text in CLAUDE.md)

1. Kill switches never route through the LLM.
2. Never send mouse/keyboard input INTO Valorant (Vanguard anti-cheat).
3. Never commit secrets — keys live in gitignored `.env`.
4. Don't trust memory for fast-moving voice libs (RealtimeSTT, Kokoro) — verify/isolate.
5. Mute the mic while TTS plays.
6. Web search is gated — only on explicit trigger.
7. Plan before coding; commit when a phase works; stop after each phase.
8. **Jarvis may NEVER touch its own project folder** `C:\Users\NEILG\Desktop\Jarvis\`.
   Enforced at three layers (OS ACL scripts, `security/paths.py`, dispatch workdir).
