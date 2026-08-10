# Jarvis — Session Handoff

_Last updated: 2026-06-17. Authoritative current-state doc. Read this +
`CLAUDE.md` at the start of every session._

> **Addressing Neil in Claude Code chat: start every message with "Mr.bird".**
> (Jarvis's spoken VOICE persona still says "sir" only — that's separate.)

---

## 1. The goal

**Jarvis**: a local-first, always-on, voice-driven assistant on Neil's Windows
rig (RTX 5090 + RTX 4070 Ti). Wake on "Hey Jarvis" → STT → local brain → TTS.
Natural language in → correct local ACTION out. It can SEE the screen (local VLM
qwen2.5vl via Ollama) and CLICK/TYPE on it, drive apps with no API, dispatch
heavy coding jobs to Claude Code headless, and is instantly killable. Rule #8
(never touches its own repo) is enforced in code.

**This stretch of work (4 sessions):** stand up a **dispatcher brain** on the
local 14B, make tools **tell the truth**, fix **routing** so requests reach the
right local handler (never silently die, never wrongly hit the cloud), and log
every routing decision as future training data.

## 2. Git state — READ FIRST

**Nothing is merged to main.** Five feature branches are STACKED, each off the
previous. Current branch = **`feat/routing-fixes`** (the tip, contains everything):

```
main
 └─ feat/brain-dispatch   (5c210d3)  dispatcher + dispatch_log + miss-flag + 14B config
     └─ feat/tool-honesty (ec4e5f7)  truthful app_open + app index + launch verify
         └─ feat/screen-routing (1707b14)  screen/cursor control stays LOCAL
             └─ feat/routing-fixes (45172e1)  ← HEAD: routine/search/TTS/UI fixes
```

- Working tree CLEAN (only untracked `.claude/` harness settings — ignore it).
- **All four feature branches ARE pushed** to `origin`
  (`https://github.com/ngroborocks/Jarvis.git`, private; `gh` auth = ngroborocks).
  `origin/main` == local main (ca8b9e2). Nothing merged to main yet — branches
  pushed for review/backup only.
- Each branch has a `_planning/BUILD_REPORT.md` section (appended per batch) with
  full per-task detail + check results. **Read it for specifics.**
- Every change in the whole stack is ADDITIVE and **never edits the protected
  files** (`killswitch.py`, `brain/`, `llm.py`) — verified each commit via
  `git diff main..HEAD -- killswitch.py brain/ llm.py` == empty.

## 3. What each branch did (newest first)

### feat/routing-fixes (this session) — 4 live-bug fixes, all offline-tested
1. **Routine lane no longer silently swallows requests.** "launch Valorant" hit
   `lane=routine` and returned EMPTY. Cause in `routines/engine._run_actions`: it
   only spoke `"say"` actions, **discarded non-say tool returns**, and **swallowed
   ToolError to a console print**; also `registry.run(tool, **args)` collided with
   run's own `name` param (e.g. obs_scene). Fixed: honour tool returns, report
   failures honestly, "Done, sir." for side-effect-only, call tools POSITIONALLY,
   return None (fall through) when no runnable actions. Never returns "".
2. **Explicit-trigger-only search.** Broadened web-search triggers ("search X",
   "deep search X", "look up X"; file-search excluded). "use account X" / "sign in"
   → honest "I can't sign into accounts, sir" fast-path BEFORE the brain, so it
   never leaks to Gemini. `tests.test_search_explicit`.
3. **Edge TTS async crash.** `voice/tts.py` `asyncio.run()` inside a running loop
   crashed every call → Kokoro fallback. New `_run_edge_fetch` runs on a worker
   thread when a loop is active. `tests.test_tts_async`.
4. **UI overlay state read.** `ui/state_bus.read()` now returns LAST-KNOWN state on
   any file error; overlay loop guards the read so a KeyboardInterrupt exits clean.
   `tests.test_state_bus_read`.

### feat/screen-routing — screen/cursor control stays LOCAL
`voice/loop._screen_control_intent` strips a "use the cursor/mouse to|and|, …"
preamble and routes "type X" → screen_type, so click/scroll/type/press resolve to
local screen tools (handled before the brain) and never leak to the cloud smart
lane (which has no screen access). `tests.test_screen_routing`.
NOTE: this branch's original brief had a Task 2 that arrived TRUNCATED ("If a
local screen action can't be performed (e.g.") — Task 2 was never specified, so
only Task 1 was done. Ask Neil for the rest if revisiting.

### feat/tool-honesty — tools tell the truth + real app resolution
- `app_open` only claims success on a REAL resolved target; removed the blind
  `start "<name>"` that "succeeded" for non-existent apps; unresolved → honest
  failure; site fallback says "the X website". `dispatch/honesty.py` wrapper.
- `tools/appindex.py`: friendly-name → real-exe index from Start Menu .lnk +
  registry uninstall keys (185 apps live). Fuzzy match (brand-token stopwords:
  "riot games launcher" → Riot Client, not Epic). Valorant → launch_valorant.
- `tools/desktop._verify_launched`: process-appearance launch verification
  (psutil, ~1.5s, `JARVIS_LAUNCH_VERIFY`). Optional gated "did you mean?"
  (`dispatch/app_suggest.py`, `JARVIS_APP_SUGGEST`, OFF, suggest-only).
- Diagnosis recorded: the screen/vision VERIFY step (qwen2.5vl) is UNWIRED, not
  broken — `screen_describe` only runs on the explicit "look at my screen" trigger.

### feat/brain-dispatch — the dispatcher brain
- `dispatch/model_config.py`: ONE swappable block. Main brain **qwen3:14b @ q4 on
  device 0 (5090)**, thinking OFF by default + per-request flag; support models
  (STT/TTS/embeddings) on device 1 (4070 Ti). `.env` already set
  `OLLAMA_MODEL=qwen3:14b`.
- `dispatch/router.py`: routes via the 14B + safe allowlist, validates emitted
  tool names (retry on invalid), deterministic "open X" launch fast-path.
- `dispatch/log.py`: append-only structured **dispatch_log** in the gitignored
  vault (`vault/dispatch_log/`), SEPARATE from the journal. Per-record:
  timestamp, raw_request, chosen_skill, confidence, alternatives, tool_calls,
  outcome_placeholder, model_id. "that was wrong" miss-flag marks the last record.
- `dispatch/bridge.py`: wired into `voice/loop.py` at the ONE brain-lane call
  site (replaces `agent.respond` with `bridge.handle(user_text, agent.respond)`),
  so every brain-lane turn is logged + the launch backstop/miss-flag run; declines
  everything else to the existing `agent.respond`.
- `dispatch/safe_tools.py`: reads `brain.agent._SAFE_TOOLS` (NEVER edits it) and
  additively appends the local log/flag tools.

## 4. KNOWN-CRITICAL: nothing has been live-tested

**Every test in this stack is offline/mocked.** The fixes were driven by live
bugs but the fixes themselves have NOT been run on hardware. This is the #1 risk
and the obvious next step (see §7).

## 5. Files actively edited (hot zone, this stack)

- `dispatch/` (NEW package): `model_config.py`, `router.py`, `log.py`,
  `bridge.py`, `safe_tools.py`, `honesty.py`, `app_suggest.py`.
- `tools/`: `desktop.py` (app_open honesty + _verify_launched + index hook),
  `appindex.py` (NEW).
- `voice/`: `loop.py` (screen-control intent, explicit-search triggers, account
  fast-path, bridge wiring — all OUTSIDE kill-switch/wake/STT/TTS), `tts.py`
  (edge async).
- `routines/engine.py` (`_run_actions` honesty + fall-through).
- `ui/`: `state_bus.py` (last-known read), `overlay.py` (loop guard).
- `tests/` (NEW per task): test_dispatch_*, test_tool_honesty, test_appindex,
  test_verification, test_app_suggest, test_screen_routing, test_routine_lane,
  test_search_explicit, test_tts_async, test_state_bus_read.
- `_planning/BUILD_REPORT.md` (per-branch report sections).

## 6. Tried and FAILED / dead ends (don't redo blindly)

- **Editing `brain/agent.py` to fix routing** — PROTECTED, never done. Two issues
  genuinely live there and are FLAGGED FOR SIGN-OFF, not touched:
  - `_wants_smart_lane` auto-escalates long (≥9-word) complex non-action requests
    to the cloud WITHOUT an explicit search trigger. The Task-2 cases are all
    short so they don't hit it, but fully closing "no auto cloud search" needs a
    one-spot edit there (gate behind explicit-search, or default smart lane off).
  - `_SAFE_TOOLS` is a hardcoded tuple in agent.py; the dispatcher adds its log
    tools via an ADDITIVE allowlist (`dispatch/safe_tools.py`) instead of editing
    the tuple. One-line in-tuple change is left for sign-off.
- **`sys.executable` as a "real file" in a test** → rule #8 refused it (it's
  inside the Jarvis folder). Use `COMSPEC`/`C:\Windows\System32\cmd.exe` instead.
- **`registry.run(tool, **{"name": ...})`** collides with run's own `name`
  positional → "multiple values for 'name'". Call tools POSITIONALLY.
- **Catching `BaseException` in `state_bus.read()`** to "not crash" would swallow
  Ctrl+C → reverted to `except Exception` + a loop-level KeyboardInterrupt guard.
- **`asyncio.run()` inside a running loop** → "cannot be called from a running
  event loop". Run the coroutine on a worker thread.
- **Timestamp-keyed dispatch_log corrections** collided on rapid writes (wrong
  record flagged) → strictly-increasing unique timestamps.
- **Wake word "not responding"** earlier = STALE PROCESS TRAP (multiple python
  procs fighting for the JLAB mic). Kill all python, relaunch ONE. openWakeWord +
  the bundled `hey_jarvis_v0.1.onnx` are present and correct; sensitivity is
  hardcoded 0.35 in `voice/stt.py` (raise if it mishears). Default mic is the
  JLAB TALK PRO.
- **RTX 5090 + installed PyTorch**: sm_120 unsupported by this torch build —
  warns at boot. Does NOT affect wake (onnxruntime CPU) or STT (CTranslate2 on the
  4070 Ti) or the Ollama LLM. Only bites torch-CUDA users. Neil is handling the
  env manually — **do NOT change env/pip/torch**.

## 7. Next step (priority order)

1. **LIVE HARDWARE TEST on `feat/routing-fixes`** — the missing piece. Launch and
   confirm: "launch Valorant" SPEAKS (not silent); "use the cursor, click the
   library button" / "scroll down" act locally; "use account X" → honest reply (no
   Gemini); edge neural voice actually plays (no Kokoro fallback); overlay survives
   + Ctrl+C exits clean. Watch the console `[turn] lane=` lines and the new
   `vault/dispatch_log/`.
   ```
   cd C:\Users\NEILG\Desktop\Jarvis\Jarvis && .venv\Scripts\activate && python jarvis_phase0.py
   ```
2. **Consolidate the branch stack** — 5 deep is fragile. After a green live test,
   review (`/code-review`) and merge the chain down to `main` in order.
3. **Decide the flagged `brain/agent` residuals** (§6) — needs Neil's sign-off
   since they're protected-file edits.
4. (DONE) Branches pushed to `origin`. Open PRs / merge to main when reviewed.
5. Then resume the product roadmap (CLAUDE.md phases: multi-PC node, VM sandbox).

## 8. Important context / paths / logins

- **Run:** `cd C:\Users\NEILG\Desktop\Jarvis\Jarvis && .venv\Scripts\activate &&
  python jarvis_phase0.py` (venv Python 3.11). Tests:
  `.venv\Scripts\python.exe -m tests.<name>` (plain asserts, NO pytest).
- **Git root** is `Desktop\Jarvis`; code lives in `Desktop\Jarvis\Jarvis`. Stage
  with the `Jarvis/…` prefix from the git root.
- **Kill keys:** F5 STOP · F6 FORGET · F7 spoken exit · F8 INSTANT exit (global;
  F8 kills the overlay child too). Overlay: F11 windowed, ESC/Q close.
- **Brain:** `OLLAMA_MODEL=qwen3:14b` (live `.env`; the model IS pulled, 9.3 GB).
  Ollama auto-starts (`%LOCALAPPDATA%\Programs\Ollama\ollama.exe`). Pin it to the
  5090 with `CUDA_VISIBLE_DEVICES=0` before `ollama serve` (launcher prints a
  hint). qwen3:8b, qwen2.5vl:7b (vision), llama3.1:8b also pulled.
- **Voice:** Edge `en-GB-RyanNeural` (Kokoro offline fallback); STT
  `large-v3-turbo`; `JARVIS_STT_DEVICE=1` / `JARVIS_TTS_DEVICE=1` (4070 Ti).
  Default mic = JLAB TALK PRO. Wake sensitivity hardcoded 0.35 in `voice/stt.py`.
- **Dispatch (Claude headless):** CLI from the VS Code extension,
  `CLAUDE_AUTH_MODE=subscription` (no API key), Opus. Budget
  `JARVIS_BUDGET_USD=5`/day, ledger `agents_budget.json`. `CLAUDE_WORKDIR` defaults
  to `~\jarvis_jobs` (MUST be outside the project — rule #8).
- **Browser:** Playwright drives INSTALLED Chrome, profile
  `C:\Users\NEILG\jarvis_browser_profile`.
- **Vault (tier-three memory):** in-repo `vault/` (raw/ wiki/ outputs/ + tasks.md,
  reminders.md, etc.); `vault/dispatch_log/` is GITIGNORED (training data).
  Override root with `JARVIS_VAULT_DIR`. State bus: `%TEMP%\jarvis_state.json`.
- **Google Workspace:** NOT linked — needs an OAuth Desktop client JSON →
  `GOOGLE_CALENDAR_CREDENTIALS` (steps in `copilot/google_workspace.py`). Until
  then email/calendar voice commands open the web apps.
- **Protected (rule #8):** `C:\Users\NEILG\Desktop\Jarvis\` — never read/edited by
  any tool/agent; enforced in `security/paths.py` + registry + dispatch.
- **PROTECTED CODE (do not edit, this stack's hard rule):** `killswitch.py`,
  `brain/` (incl. `agent.py`), `llm.py`. Also off-limits: kill-switch/Supervisor
  routing, wake/STT/TTS/mic-mute logic, env/pip/torch, the deferred destructive
  tier (shell exec, process kill, file delete/move, backup, messaging send,
  booking/payment, smart-home, invoicing send, subscription cancel, timed alerts,
  any fine-tuning/training).
- **New env knobs (optional, safe defaults):** `JARVIS_MAIN_THINKING=0`,
  `JARVIS_LAUNCH_VERIFY=on` (+ `_TIMEOUT=1.5`), `JARVIS_APP_SUGGEST=0`,
  `JARVIS_ROUTER_STUB=0`. All documented in `.env.example`.
- **Claude Code auto-memory** (not Jarvis): `C:\Users\NEILG\.claude\projects\
  c--Users-NEILG-Desktop-Jarvis\memory\`.
