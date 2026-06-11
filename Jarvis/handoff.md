# Jarvis — Session Handoff

_Last updated: 2026-06-10 (Brain Routing v2 mega-session). Authoritative current-state doc._
_Read this + `CLAUDE.md` at the start of every session._

---

## 1. The goal

Build **Jarvis** — a local-first, always-on, voice-driven assistant for Neil on a
Windows gaming rig (RTX 4070 Ti, 12 GB). Wakes on "Hey Jarvis", British neural
voice, addresses Neil ONLY as "sir" (never "Neil"/third person). Local brain
(qwen3:8b) handles wake/STT/chat/tool-calls; heavy coding jobs dispatch to
Claude Code headless. Instantly killable.

## 2. Where we are (phase status)

- **Phase 0–5:** COMPLETE. Phase 5 v3 cinematic HUD committed (`0e21afa`).
- **Phase 6 (Deep Learning) + Phase 7 (Co-Pilot core):** BUILT + committed
  (`dc4190d`); unit-tested, needs more voice-level hardware mileage.
- **Brain Routing v2 (option A):** BUILT + live-tested 8/8 (`abddac2`) — local
  tool-calling agent on the chat fallback; smart lane → Grok for complex
  questions; turn-gated search tools (rule #6 kept deterministic).
- **Desktop control:** real window mgmt + app/site opening, live-verified
  (notepad E2E, intent parser 24/24).
- **Phase 8 (VM):** spec only — explicitly deferred by Neil.

Latest commits: `0e21afa` HUD v3 · `d3e470e` voice/stability · `dc4190d`
Phases 6+7 · `abddac2` Brain Routing v2 + desktop. Tree clean. **Still no
GitHub remote.**

## 3. Environment quick facts

- Run: `cd Jarvis && .venv\Scripts\activate && python jarvis_phase0.py`
- Brain: **qwen3:8b** via `OLLAMA_MODEL` in .env (llama3.1:8b also pulled).
  Supervisor auto-starts Ollama (`OLLAMA_BIN` override).
- Voice: Edge TTS `en-GB-RyanNeural` (Kokoro auto-fallback offline);
  STT `small.en` float16 GPU, wake-clip fix (`JARVIS_STT_WAKEBUFFER=0.4`,
  `PREBUFFER=2.5`).
- Kill switches: **F5 STOP · F6 FORGET · F7 spoken exit · F8 INSTANT EXIT**
  (global; F8 also kills overlay child). Overlay: borderless-windowed (stays
  visible on focus loss), F11 toggles windowed, ESC/Q closes.
- Search: `AI_SEARCH_PROVIDER=grok`, `GROK_MODEL=grok-4`,
  `GEMINI_MODEL=gemini-2.5-flash` (Gemini AQ. key still suspect).
- Installed this session: `edge-tts`, `obsws-python`; model `qwen3:8b` pulled.

## 4. Dev check harnesses (run from code dir, all green 2026-06-10)

- `python -m tools._phase234_check` — security/dispatch/files/gating (19 ✓)
- `python -m tools._desktop_check` — live window E2E + intents (11 ✓)
- `python -m brain._agent_check` — live tool-calling agent vs local model (8 ✓)
- `python -m ui._overlay_smoke` — HUD offscreen render
- `python -m copilot._briefing_smoke` — Phase 7 sources/briefing

## 5. Known issues / next steps

1. **Gemini `AQ.` key** still unverified/likely dead — Grok is default.
2. **CPU temp** shows n/a unless LibreHardwareMonitor is running (board has no
   ACPI thermal zone).
3. **GROK_MODEL=grok-4** — if xAI rejects it for this account, error message
   will say so; fall back to `grok-3` or try `grok-4-fast-non-reasoning`.
4. Voice-level hardware pass still pending for: Phase 6 learn run end-to-end,
   Phase 7 briefing by voice, smart-lane Grok turn, Edge voice quality.
5. Candidate next builds (Neil to approve): confirm-gate framework for
   destructive acts; Gmail/Calendar integration; barge-in interruption;
   pywinauto typing-into-apps; HUD business view; GitHub remote + push;
   Phase 8 VM.

## 6. Hard rules — unchanged (full text in CLAUDE.md)

Kill switches LLM-free · no input into Valorant · no secrets in git · verify
voice libs on hardware · mic muted during TTS · web search gated (now: agent
search tools attach only on search-intent turns — deterministic, not model
judgment) · plan→test→commit · **rule #8: never touch
`C:\Users\NEILG\Desktop\Jarvis\`** (enforced in paths/registry/dispatch and
the agent only ever requests tools — it executes nothing directly).
