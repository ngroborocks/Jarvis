# Jarvis — Session Handoff

_Last updated: 2026-06-11 (planner + ultra-review session). Authoritative current-state doc._
_Read this + `CLAUDE.md` at the start of every session._

---

## 1. The goal

**Jarvis**: local-first, always-on, voice-driven assistant on Neil's RTX 4070 Ti
(12GB) Windows rig. Wakes on "Hey Jarvis", British neural voice, addresses Neil
ONLY as "sir". Natural language in → correct ACTION out: local brain (qwen3:8b
tool-calling) + deterministic keyword fast-paths + a step-planner for compound
goals + Claude agents for heavy/complex work. Instantly killable, rule #8
(never touches its own repo) enforced in code.

## 2. How the brain routes a spoken turn (read this to debug "X didn't work")

Console prints `[turn] lane=...` for every turn — check it FIRST.

1. **Confirm gate** (`tools/confirm.py`) — if a risky action is staged, this
   utterance resolves it (yes/no) and nothing else runs.
2. **Keyword fast-paths** (voice/loop.py, deterministic, instant): time/date ·
   briefing · day summary · learning (learn/know/progress) · "Claude, X"
   dispatch · journal reload · "ask grok/gemini" · gated web search ("search
   the web for") · "work on my X project" (confirm-gated) · inbox · index ·
   **planner** ("play X", "do this: ...", "...then...") · **tasks** ("new task
   X") · tab close/browser close (confirm-gated) · "type X into Y" ·
   email/calendar (Google API if linked, else opens the web app) · job status
   · file ops ("find/open/read my X" — service words excluded) · **desktop
   intents** ("open/minimize/restore/focus/close X", "search youtube for X")
   · screen capture/describe · taught routines.
3. **Fallback brain** (`brain/agent.py`): qwen3:8b with the SAFE tool registry
   attached (Ollama function calling). It analyzes; chat stays chat, actions
   call tools. Smart lane: complex questions → Grok → Gemini → **Claude CLI
   one-shot (subscription)** → local. Search tools only attach on turns whose
   own words show search intent (rule #6 stays deterministic). Anti-rickroll:
   it may not open URLs the user didn't name. Honesty rule + refusal-retry
   (won't claim un-done actions; won't say "as an AI I can't access files").
4. **Execution layers**: registry (gates) → tools (desktop ctypes windows,
   Playwright page control, files w/ rule #8, OBS...) → for multi-step goals
   `brain/planner.py` (goal → JSON step list → sequenced registry calls) →
   for heavy jobs `agents/taskboard.py` (Claude manager on Fable, Sonnet/
   Haiku subagents, HUD progress, budget watcher).
5. **Recording**: every lane records to working memory + journal.md + a daily
   thought log (`memory/thoughts/YYYY-MM-DD.md`, "summarize your day").

## 3. Current state

- Phases 0–7 COMPLETE and committed; Phase 8 = Additions & Multi-PC (in
  progress, this is the rolling wishlist home); Phase 9 = VM sandbox (runbook
  at `scripts/phase8_vm_runbook.md`, manual build pending).
- Latest commits (all local — **NO GitHub remote yet**; `gh auth login` then
  create+push, Neil must do the interactive login):
  `43ed579` planner+Playwright · `354059a` ultra-review fixes ·
  `95ded72` root-causes · `8c81764` routing/sites · `7d6c509` taskboard ...
- **Live-verified on hardware this session**: Playwright drove installed
  Chrome → YouTube search → clicked first result → real watch page
  (lofi girl stream). Planner produced correct step lists from qwen3.
  Tool-calling agent 8/8 incl. confabulation trap. Notepad window E2E.
- Ultra-review (local max-effort) found+fixed 7 bugs incl. a money bug
  ("task status" dispatched a paid job), a session-killing NameError, and a
  stale WRAP_UP.txt that would cripple all future tasks.

## 4. Files actively being edited (hot zone)

`voice/loop.py` (routing chain — biggest file, touch carefully),
`brain/agent.py`, `brain/planner.py`, `tools/desktop.py`, `tools/browser.py`,
`agents/taskboard.py`, `ui/panels.py`/`ui/particles.py`/`ui/sysstats.py`.
Dev harnesses (run after ANY change): `python -m tools._phase234_check` ·
`python -m tools._desktop_check` · `python -m brain._agent_check` ·
`python -m ui._overlay_smoke` · `python -m copilot._briefing_smoke`.

## 5. Tried and FAILED (don't retry blindly)

- **xAI Grok API**: account has NO credits (Grok Pro ≠ API credits) AND the
  old `search_parameters` Live Search is retired (HTTP 410). Plain chat would
  work WITH credits; live grounding needs their new Agent Tools API.
- **Gemini**: `AQ.`-prefix key, auth unresolved (403/503s). Parked by Neil.
- **`playwright install chromium`**: blocked by local SSL interception — NOT
  needed; we drive installed Chrome via `channel="chrome"`.
- **CPU temp**: board exposes no ACPI thermal zone; only works if
  LibreHardwareMonitor is running (sysstats probes its WMI).
- **Fixed thresholds for barge-in**: speech peaks ~0.15–0.35 on our RMS scale
  — fixed 0.45 was unreachable; adaptive baseline now (cap 0.25 if user
  already talking). If still flaky: JARVIS_BARGE_DEBUG=1 prints baseline/peak.
- **STT models**: small.en mis-heard slang ("lofi"→"low five"). Default now
  large-v3-turbo (downloads on first boot) with auto-fallback ladder.
  Watch the `[stt] model=` boot line — a stale .env pin once kept small.en.
- **Edge-TTS**: works; remember it needs internet (Kokoro auto-fallback).

## 6. Next steps (priority order)

1. **Neil hardware pass on the new chain** (HE MUST RESTART FIRST — several
   "all fail" reports were tests against a stale running process):
   "play lofi beats on youtube" → video actually plays; "search youtube for
   jazz"; "do this: open reddit and click the first post"; "new task ..." →
   Fable-managed crew; barge-in (talk over it); `[turn] lane=` lines.
2. `gh auth login` (Neil, interactive) → create private repo → push all.
3. xAI credits OR wire their Agent Tools API; Gemini key resolution (parked).
4. Multi-PC node agent (Phase 8 headline) — design in CLAUDE.md.
5. Phase 9 VM build (runbook ready).

## 7. Important context / paths / logins

- Run: `cd C:\Users\NEILG\Desktop\Jarvis\Jarvis && .venv\Scripts\activate &&
  python jarvis_phase0.py` (venv Python 3.11).
- Kill keys: **F5 STOP · F6 FORGET · F7 spoken exit · F8 INSTANT exit** (any
  window; F8 kills overlay child too). Overlay: F11 windowed toggle, ESC/Q close.
- Brain: `OLLAMA_MODEL=qwen3:8b` (.env); Ollama auto-starts
  (`%LOCALAPPDATA%\Programs\Ollama\ollama.exe`). llama3.1:8b also pulled.
- Voice: Edge `en-GB-RyanNeural`; STT `large-v3-turbo` cuda fp16; buffers
  wake 0.2 / pre 3.0; vocab bias via JARVIS_STT_VOCAB.
- Dispatch: Claude CLI auto-resolved from newest VS Code extension
  (currently 2.1.172), `CLAUDE_AUTH_MODE=subscription` (signed-in CLI, no
  API key), Opus for "Claude, X"; taskboard manager =
  `JARVIS_TASK_MANAGER_MODEL=claude-fable-5` (Sonnet/Haiku subagents via
  prompt). Budget `JARVIS_BUDGET_USD=5` daily, ledger `agents_budget.json`.
- Browser control: Playwright drives INSTALLED Chrome, profile at
  `C:\Users\NEILG\jarvis_browser_profile` (separate from Neil's daily Chrome
  — log into YouTube/Google there once for logged-in actions). Stale
  `Singleton*` lock files are auto-cleared on launch retry.
- Google Workspace: not linked; needs OAuth Desktop client JSON →
  `GOOGLE_CALENDAR_CREDENTIALS` (steps in `copilot/google_workspace.py`).
  Until then email/calendar voice commands open the web apps.
- OBS websocket pwd in .env; obsws-python installed.
- State bus file: `%TEMP%\jarvis_state.json` (override JARVIS_STATE_FILE).
- Protected (rule #8): `C:\Users\NEILG\Desktop\Jarvis\` — never touched by
  any tool/agent path; enforced in security/paths.py + registry + dispatch.
