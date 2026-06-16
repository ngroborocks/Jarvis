# Jarvis — Session Handoff

_Last updated: 2026-06-16 (vault+skills merged; skill flesh-out batches 1–2).
Authoritative current-state doc. Read this + `CLAUDE.md` at the start of every
session._

> **Addressing Neil in Claude Code chat: start every message with "Mr.bird".**
> (Jarvis's spoken VOICE persona still says "sir" only — that's separate.)

---

## 1. The goal

**Jarvis**: local-first, always-on, voice-driven assistant on Neil's RTX 4070 Ti
(12GB) Windows rig. Wakes on "Hey Jarvis", British neural voice, addresses Neil
ONLY as "sir". Natural language in → correct ACTION out: local brain (qwen3:8b
tool-calling) + deterministic keyword fast-paths + step-planner for compound
goals + Claude agents for heavy work. It can SEE the screen (local VLM) and
CLICK/TYPE on it. Instantly killable; rule #8 (never touches its own repo)
enforced in code. North star = the **Computer Control Loop** (CLAUDE.md):
perceive→reason→act→verify→loop.

**This session's thread of work:** turning the ~86 scaffolded skill stubs into
**working skills**, one branch-batch at a time, each reusing existing tools + the
vault, with tests, stopping for Neil's review between batches.

## 2. Git state — READ FIRST

- **Branch: `feat/flesh-skills`** (off `main`), working tree otherwise CLEAN
  except the items in §11.
- **`feat/vault-and-skills` was MERGED to `main`** — the vault, working-memory
  budget, and 86 skill stubs are now live on main.
- **`feat/flesh-skills` commits (newest first):**
  - `docs: handoff + research notes` (this commit)
  - `ff7839d` skills(information): news + weather + daily-brief  ← batch 2
  - `b26105f` skills(productivity): notes + tasks (vault-backed) ← batch 1
- **Remote:** `origin = https://github.com/ngroborocks/Jarvis.git`. This branch
  is pushed to origin (Neil asked for it this session). **Do NOT merge to main
  and do NOT touch main without Neil** — batches are reviewed first.
- **`_planning/BUILD_REPORT.md`** is the authoritative per-batch spec/report for
  the vault+skills+flesh-out work — read it for full detail.

## 3. How the brain routes a spoken turn (debug "X didn't work" here)

Console prints `[turn] lane=...` every turn — check it FIRST.

1. **Confirm gate** (`tools/confirm.py`) — a staged risky action consumes the
   next utterance (yes/no); nothing else runs.
2. **Wake-strip**: `route_text = _WAKE_RE.sub("", user_text)` feeds ALL keyword
   routing (STT often keeps "Hey Jarvis,"). Memory/journal keep original text.
3. **Keyword fast-paths** (`voice/loop.py`, deterministic): time/date · briefing ·
   day summary · learning · "Claude, X" dispatch · journal reload · ask
   grok/gemini · gated web search · **weather** ("what's the weather", "weather
   in X") · **news** ("what's the news", "news about X") · "work on my X
   project" · inbox · index · planner · **tasks** ("add a task…", "list my
   tasks", "mark task 2 done") · tab/browser close · "type X into Y" ·
   email/calendar · job status · file ops · desktop intents · screen control ·
   screen capture/describe · **notes** ("add a note saying…", "read my notes") ·
   taught routines.
4. **Fallback brain** (`brain/agent.py`): qwen3:8b + SAFE tool registry via
   Ollama function calling. Guards: live-data guard, refusal-retry,
   meta-narration retry, anti-rickroll URL. `_SAFE_TOOLS` now also includes
   `task_add/list/done`, `daily_brief`, and the vault read tools. **Gated tools
   (`web_search`, `weather`, `news`, `ai_search`) are NOT in `_SAFE_TOOLS`** —
   they fire only via the explicit fast-paths (allow_gated=True).
5. **Output sanitizer** (`brain/sanitize.py`, in `_say()`): strips tool-JSON,
   "as an AI", bare tool names, etc.
6. **Execution**: registry (gates) → tools → planner → taskboard. Vault
   write-back + working-mem trim run per turn.
7. **Recording**: working memory + `journal.md` + `memory/thoughts/YYYY-MM-DD.md`.

## 4. What's NEW this session

### On `main` (merged from feat/vault-and-skills)
- **Vault (tier-three memory)** `memory/vault.py`: `capture/promote/write_output/
  read/search/linked/recall` + guarded `purge`. Local file I/O only — NO
  embeddings/network/API. `tools/vault_tools.py` (vault_search/read/recall,
  local + ungated). Dispatch writes finished jobs to `vault/outputs/`.
  `memory/forget_guard.py` declares vault/journal/skills as FORGET-protected.
- **Working-memory budget** `brain/memory_budget.py`: caps RAM convo
  (`JARVIS_WORKING_MEM_MAX_TURNS=20`); overflow → summarize oldest into
  `vault/raw/` (local model) or plain-truncate if model down. Invoked from
  `voice/loop.py` — **no edit to `brain/llm.py`**.
- **Skills scaffold**: 86 SKILL.md / 15 branches under `skills/` +
  `skills/registry.py` loader. 16 info-only skills carry `## Boundaries`.

### On `feat/flesh-skills` — batch 1 (Productivity)
- **`notes` repointed to the vault**: `tools/notes.py` `note_add`/`note_read` now
  capture into `vault/raw/` (tagged `note`). **One-time migration** imports an
  existing `~/Documents/jarvis_notes.md` into the vault and renames the original
  to `…jarvis_notes.md.bak` (idempotent; no-op if absent). Tool names + voice
  triggers unchanged. `vault.capture` gained an optional `tags=` arg (additive).
- **`tasks` (new `tools/tasks.py`)**: a single Obsidian checklist `vault/tasks.md`.
  `task_add` (`!`/`!!` priority), `task_list` (priority-ordered; that numbering is
  the index), `task_done` (case-insensitive substring · index "mark task 2 done"
  · ambiguous → asks which).

### On `feat/flesh-skills` — batch 2 (Information)
- **`weather` (new `tools/weather.py`)**: keyless **Open-Meteo** (geocode +
  current/forecast, WMO descriptions). **Gated**; location from arg or
  `WEATHER_LOCATION`.
- **`news` (new `tools/news.py`)**: short brief by topic, **reusing** the
  DuckDuckGo fetcher in `tools/websearch.py`. **Gated**; topic from arg or
  `NEWS_TOPICS`.
- **`daily-brief`**: reuses the Phase-7 briefing (`copilot/briefing.py`);
  `tools/daily_brief.py` exposes `daily_brief()`. Added `tasks`/`weather`/`news`
  source collectors to `copilot/sources.py` — tasks always-on (reads
  `vault/tasks.md`); weather/news **opt-in** (`WEATHER_LOCATION`/`NEWS_TOPICS`) so
  the always-on briefing makes no surprise network calls.

## 5. Current config (live `.env`, non-secret)

`OLLAMA_MODEL=qwen3:8b` · `CLAUDE_MODEL=claude-opus-4-8` ·
`JARVIS_TTS_VOICE=en-GB-RyanNeural` · `JARVIS_STT_MODEL=large-v3-turbo` ·
`JARVIS_PERSONALITY=free` · `JARVIS_VISION_MODEL=qwen2.5vl:7b` · `JARVIS_UI=on` ·
**`AI_SEARCH_PROVIDER=none`** (Grok no credits + Gemini AQ. key dead).
New knobs (all optional, documented in `.env.example`):
`JARVIS_WORKING_MEM_MAX_TURNS=20` · `JARVIS_VAULT_DIR` (default in-repo `vault/`) ·
`WEATHER_LOCATION` (blank = ask) · `NEWS_TOPICS` (comma list; blank = no news in
briefing).

## 6. Test / harness status (all GREEN on this checkout, 2026-06-16)

Run from `…\Jarvis\Jarvis` with `.venv\Scripts\python.exe -m tests.<name>`:
- **New this session:** `tests.test_skills_productivity` 9/9 ·
  `tests.test_skills_information` 8/8 (fully offline — network fetchers
  monkeypatched).
- `tests.test_vault` 8/8 · `tests.test_working_memory` 3/3 ·
  `tests.test_skills` 5/5.
- `tests.test_phase3a`: **passes ONLY when provider keys are cleared**
  (`GEMINI_API_KEY= GROK_API_KEY= …`). With the real `.env` it fails one case
  (`test_ai_search_gated_and_no_key` asserts NO Gemini key, but `.env` has one) —
  **pre-existing/environmental, not a regression.**
- Older sweeps (screen/sanitize sessions): `brain._scenario_check` 119/0,
  `brain._sanitize_check` 42/42, `tools._screen_control_check` 29/29.

## 7. Files actively edited (hot zone)

Skill flesh-out (current): `tools/notes.py` · `tools/tasks.py` · `tools/weather.py`
· `tools/news.py` · `tools/daily_brief.py` · `copilot/sources.py` ·
`tools/bootstrap.py` · `brain/agent.py` (`_SAFE_TOOLS`/`_ARG_NAME`) ·
`voice/loop.py` (fast-paths) · `skills/registry.py` (`tools:` field) ·
`memory/vault.py` (tags arg) · the per-skill `SKILL.md` files ·
`tests/test_skills_*.py` · `_planning/BUILD_REPORT.md`.
Core routing (stable but central): `voice/loop.py`, `brain/agent.py`,
`brain/sanitize.py`.

## 8. Approach / discipline for this work (so the next session stays safe)

- **ADDITIVE ONLY for safety files: never edit `supervisor.py`, `killswitch.py`,
  or `brain/llm.py`.** New behavior goes in new modules wired from non-protected
  files (`voice/loop.py`, `brain/agent.py`, `tools/bootstrap.py`). Verified clean
  in every commit via `git diff --cached --name-only | grep -E …`.
- **Reuse, don't duplicate**: a "working skill" = real logic in `tools/<skill>.py`
  (reusing existing tools + the vault), registered into the tool registry, plus a
  fleshed `SKILL.md` with a `tools:` frontmatter line linking to its tools, plus
  a batch test. Skills are surfaced via `skills/registry.py`.
- **Network/external = gated** (rule #6): register `gated=True`, run only via an
  explicit voice trigger that sets `allow_gated=True`. Briefing network sources
  are opt-in via env.
- **Tests in the existing plain style** (`python -m tests.<name>`, asserts +
  "ok" prints, runnable via `__main__`); no pytest in the venv. Network is
  monkeypatched so tests run offline. Vault tests point at a temp dir via
  `vault.set_root()`.

## 9. Tried and FAILED (don't retry blindly)

This session:
- **Bash heredoc with apostrophes** (`python - <<'PY' … "Jarvis's" … PY`) → shell
  "unexpected EOF" error. Fix: write the generator to a temp `.py` file (outside
  the repo) and run it, or avoid apostrophes in heredocs.
- **`test_phase3a` "no key" case** fails whenever a real `GEMINI_API_KEY` is in
  `.env`. Not a regression — run it with the provider keys cleared to confirm.

Carried over (still true):
- **xAI Grok API**: no credits + old Live Search retired (410). **Gemini**: AQ.
  key fails auth. Both OFF (`AI_SEARCH_PROVIDER=none`).
- **pyautogui clicks** clamp to the primary monitor → use raw Win32.
- **VLM grounding**: use qwen2.5vl's native bbox phrasing + an "entire image"
  anchor; downscale screenshots to ~1344px (full-res overflows context).
- **STALE PROCESS TRAP**: F8-kill and relaunch before judging "it's broken".
- **`playwright install chromium`** blocked by SSL interception → drive installed
  Chrome via `channel="chrome"`. **Edge-TTS** needs internet (Kokoro fallback).

## 10. Next steps (priority order)

1. **Batch 3 — Communication: `email-triage`, `calendar`** (Gmail / Google
   Calendar). Reuse `copilot/google_workspace.py`; it needs OAuth
   (`GOOGLE_CALENDAR_CREDENTIALS`) — currently NOT linked, so expect to wire the
   connect flow and gate the network calls. Stop for review after.
2. Remaining flesh-out batches, most-used first (Development: coding-general,
   debugging; then system-control, content-creative, learning, meta, etc.).
3. **Two pending Neil sign-offs:** (a) **FORGET-ALL semantics** — notes + tasks
   currently SURVIVE FORGET-ALL (they live in the FORGET-protected vault); say so
   if you'd rather they be wiped. (b) **vault tracked vs gitignored** (BUILD_REPORT
   §3) — left tracked.
4. Headline goal: autonomous **Computer Control Loop** executor
   (look→click→verify into multi-step task completion).

## 11. Loose ends in the working tree

- **`handoff.md` (this file)** previously carried an uncommitted, non-mine edit
  (the "Mr.bird" note + 2026-06-16 restructure). It is now folded into this
  committed update — that content is preserved here.
- Nothing else uncommitted is expected after this commit. `git status` should be
  clean on `feat/flesh-skills`.

## 12. Important context / paths / logins

- **Run**: `cd C:\Users\NEILG\Desktop\Jarvis\Jarvis && .venv\Scripts\activate &&
  python jarvis_phase0.py` (venv Python 3.11). **Git root is one level up**
  (`Desktop\Jarvis`); project code in `Desktop\Jarvis\Jarvis`. Stage with the
  `Jarvis/…` prefix from the git root.
- **Kill keys**: F5 STOP · F6 FORGET · F7 spoken exit · F8 INSTANT exit (global).
  Overlay: F11 windowed, ESC/Q close.
- **Ollama** auto-starts (`%LOCALAPPDATA%\Programs\Ollama\ollama.exe`); models:
  qwen3:8b, qwen2.5vl:7b (vision), llama3.1:8b, llama3.2.
- **Dispatch**: Claude CLI from the VS Code extension,
  `CLAUDE_AUTH_MODE=subscription` (no API key), Opus. Budget
  `JARVIS_BUDGET_USD=5`/day, ledger `agents_budget.json`. `CLAUDE_WORKDIR`
  defaults to `~\jarvis_jobs` (MUST be outside the project — rule #8).
- **Browser**: Playwright drives INSTALLED Chrome, profile
  `C:\Users\NEILG\jarvis_browser_profile`.
- **Vault**: `vault/` in-repo (`raw/ wiki/ outputs/` + top-level `tasks.md`);
  override with `JARVIS_VAULT_DIR`. **Notes**: now in the vault (`vault/raw/`,
  tagged `note`); legacy `~/Documents/jarvis_notes.md` is migrated to `.bak` on
  first use. **State bus**: `%TEMP%\jarvis_state.json`.
- **Google Workspace**: NOT linked (email/calendar open web apps until an OAuth
  client JSON → `GOOGLE_CALENDAR_CREDENTIALS`). This is batch 3's main dependency.
- **Protected (rule #8)**: `C:\Users\NEILG\Desktop\Jarvis\` — never touched by any
  tool/agent path; enforced in `security/paths.py` + registry + dispatch. Screen
  control also refuses Valorant (rule #2) and Jarvis's own windows.
- **Claude Code auto-memory** (not Jarvis): `C:\Users\NEILG\.claude\projects\
  c--Users-NEILG-Desktop-Jarvis\memory\`.
