# Jarvis — Session Handoff

_Last updated: 2026-06-07 (session 2). Read this at the start of any new session before touching code._

## SESSION 2 SUMMARY (read this first)
Reviewed Phase 1/2 + built Phase 3 (all unit-tested, NONE voice-tested on hardware).
Commits (LOCAL ONLY, no remote): `4df3675` P1/2 review + Rule #8 enforcement ·
`2d159ed` Phase 3A + dispatch auth · `fd45202` Phase 3B/3C · `8c88e9f` smart search routing.
- **Code-review fixes:** dispatch trigger now address-form only; follow-up listener aborts its
  orphan recorder thread + STOP breaks the wait; journal/ledger anchored to code dir; forget/think lock.
- **Rule #8 enforcement (3 layers):** `security/paths.py` (is_protected_path / check_command_safety /
  assert_safe_workdir, re-exported from supervisor); dispatch refuses workdir inside project (default
  `~/jarvis_jobs`); `scripts/lock_jarvis_folder.ps1` + unlock (manual icacls — supervisor never auto-toggles).
- **Dispatch auth:** `CLAUDE_AUTH_MODE` = subscription | api_key (default subscription = signed-in
  claude CLI, no separate bill). Set `CLAUDE_BIN` in .env (claude NOT on PATH).
- **Phase 3A:** `tools/registry.py` (SAFE/GATED chokepoint) + `routines/` engine+store (taught rules,
  survive FORGET, seeded "start my stream" / "launch valorant"). Teaching grammar: "when I X, say Y".
- **Phase 3B/3C:** `tools/launch|obs|browser|streaming|websearch` — lazy imports, graceful if dep missing.
  Web search GATED (rule #6), only via "search the web for…". Valorant chain = launch only (rule #2).
- **Smart search routing:** simple→DuckDuckGo, complex→Gemini/Grok (`tools/search_router.py` +
  `ai_search.py`, REST/no SDK, falls back to DDG w/o key). "ask gemini/grok …" forces a provider.
- **Tests:** `python -m tests.test_phase3a` → 9 pass (one skip needs ollama). Nothing voice-tested yet.

---

---

## Goal

Build a local-first, always-on voice assistant for Neil (neilgupta999@gmail.com) that:
- Runs on his Windows gaming rig (RTX 4070 Ti, 12 GB VRAM)
- Wakes on "Hey Jarvis", talks back in a British voice (Kokoro `bm_george`)
- Addresses Neil as "sir" (occasionally "Neil" for emphasis)
- Can be killed instantly via hotkey — kill paths NEVER route through the LLM
- Dispatches heavy coding jobs to Claude Code headless (Phase 2+)
- Eventually: file access (Phase 4), UI overlay (Phase 5), deep-learning RAG mode (Phase 6)

---

## Environment / important context

| Thing | Value |
|---|---|
| Project root (git) | `C:\Users\NEILG\Desktop\Jarvis\` |
| Code lives in | `C:\Users\NEILG\Desktop\Jarvis\Jarvis\` |
| Python venv | `Jarvis\Jarvis\.venv\` — Python **3.11.9** (must be 3.11; openWakeWord breaks on 3.13+) |
| venv python (absolute) | `C:\Users\NEILG\Desktop\Jarvis\Jarvis\.venv\Scripts\python.exe` |
| Activate venv | `cd C:\Users\NEILG\Desktop\Jarvis\Jarvis` then `.venv\Scripts\activate` |
| Run Jarvis | `python jarvis_phase0.py` (or `python supervisor.py`) |
| Ollama | Running at `localhost:11434`; `llama3.1:8b` is pulled |
| GPU | RTX 4070 Ti — **torch is CPU-only right now** (CUDA torch not yet installed) |
| AutoHotkey | v2.0.26 installed — **but no longer needed** (hotkeys now in-process) |
| `claude` CLI | **NOT on PATH** in any shell. Must set `CLAUDE_BIN` in `.env` for Phase 2. |
| Git identity | name: Neil Gupta, email: neilgupta999@gmail.com |
| TEMP dir (PS + Python agree) | `C:\Users\NEILG\AppData\Local\Temp` |

**Note:** PowerShell working dir defaults to the git root `...\Jarvis\`, NOT the code dir
`...\Jarvis\Jarvis\`. The venv is one level deeper than you'd expect.

---

## Current code state (all phases CODED; Phase 1 mostly hardware-confirmed this session)

### Phase 0 — COMPLETE + committed (`94621e5`)
Wake → STT → LLM → TTS loop. GPU auto-detect launcher. Modular layout.

### Phase 1 Part A — kill switches: CONFIRMED WORKING via signal file this session
STOP / FORGET / RELOAD / EXIT all fire correctly (saw `[kill]` prints + heard voice
confirmations). Committed earlier as `0bf6ed6` (AHK version); rewired this session.

### Phase 1 Part B — follow-up window: CODED, follow-up timeout bumped to 10s
After Jarvis speaks, mic stays hot `FOLLOW_UP_TIMEOUT = 10.0` s so Neil can reply without
the wake word (`voice/loop.py`). Wake-word bypass via `listen_for_followup` in `voice/stt.py`
is still **[FLAG]** — verify on hardware; fallbacks documented in the FLAG comment there.
(Was not explicitly re-tested this session — STOP/FORGET debugging took priority.)

### Phase 2 — Claude dispatch: CODED, awaiting hardware test
New `agents/` package. Say **"Claude, <task>"** → headless `claude -p … --output-format json`
runs on a background thread (non-blocking), records cost, then announces via speak + desktop
toast + optional ntfy phone push. Daily USD budget cap. NOT yet run end-to-end (needs `.env`
with API key + `CLAUDE_BIN`).

### Phase 3–6 — not started (specs in CLAUDE.md)
- Phase 3: Tools & routines (Playwright, OBS, gated web search, routine engine, Valorant chain)
- Phase 4: Screen + **file system access** (expanded this session) — search/read/open files,
  Claude hand-off, watched `inbox\` folder, confirm-before-write, local file index
- Phase 5: cyan-on-black UI overlay
- Phase 6: **Deep Learning Mode** (added this session) — "Jarvis, learn X" → background research
  agent → local vector store (`memory/topics/<topic>/`) → RAG Q&A, progress bar to HUD

---

## Files actively edited THIS session

| File | What changed this session |
|---|---|
| `voice/loop.py` | `FOLLOW_UP_TIMEOUT` 5→10s. (Dispatch trigger + `_say` lock + `on_done` from Phase 2.) |
| `voice/stt.py` | Added `post_speech_silence=1.3` param (more time to finish talking). `listen_for_followup`. |
| `voice/tts.py` | **Bug fixed:** STOP barge-in now uses duration-based poll (`time.monotonic`), not the bogus `sd.get_stream()`. |
| `killswitch.py` | **Encoding fix** (`_read_signal` handles UTF-16/BOM). Added `exit`. Refactored kill logic into shared `do_stop/do_forget/do_reload/do_exit`. Added startup + per-signal debug prints. |
| `killswitch.ahk` | Hotkeys → F9/F10/F11 (removed Ctrl+Alt combos + the 2s hold). **Now optional.** |
| `hotkeys.py` | **NEW.** In-process global hotkeys via `keyboard` lib — F9=STOP F10=FORGET F11=EXIT. Primary kill path now. |
| `supervisor.py` | Starts `start_hotkeys(speak)`. Prints dispatch status + new hotkey hint. |
| `agents/*` | NEW package (config/budget/notify/dispatch) — Phase 2. |
| `CLAUDE.md` | Expanded Phase 4 (file access), added Phase 6 (deep learning), added HARD RULE #8 (never touch own project files). |
| `requirements.txt` | Added `python-dotenv`, `winotify`, `keyboard`. |
| `README.md`, `.env.example`, `.gitignore` | Phase 2 docs / template / ledger ignore. |

---

## What we TRIED that FAILED (this session)

1. **Kill switch "not working" — root cause #1: encoding.** PowerShell `Out-File` writes
   **UTF-16LE + BOM** by default; the reader expected UTF-8, so `"forget"` never matched.
   Fixed with `_read_signal()` (binary read + tolerant decode). Always use
   `Out-File -Encoding utf8` when testing manually.
2. **STOP didn't cut speech — root cause #2: bad API.** `sd.get_stream()` is only valid inside
   a sounddevice stream callback; called after `sd.play()` it returned `None`, so the polling
   loop never ran and speech played to completion. Fixed with a duration-based poll loop.
3. **No way to exit the program.** STOP only set an event; nothing terminated the process.
   Added `exit` signal → `os._exit(0)` and an EXIT hotkey.
4. **AHK hotkeys unreliable.** AHK debug log proved the hotkeys fired and wrote the file
   (F9 worked), but the AHK→tempfile→Python chain was never confirmed end-to-end and had too
   many failure points. Ctrl+Alt+Space / Ctrl+Alt+Shift+K combos seemed blocked. The 2s hold
   on FORGET kept returning early (released too soon). **Decision: abandon AHK** for the
   primary path — moved hotkeys in-process via the `keyboard` library (`hotkeys.py`).
5. **`claude` CLI not found** anywhere on PATH (checked npm global, LOCALAPPDATA, .local,
   .claude). It's bundled in the VS Code extension. Phase 2 requires setting `CLAUDE_BIN` in
   `.env` to the full path before dispatch will work.

---

## Architecture (current)

```
jarvis_phase0.py        thin shim
    └── supervisor.py   owns all children + kill paths
            ├── hotkeys.py        [keyboard lib] F9/F10/F11 → kill actions (PRIMARY)
            ├── [thread] killswitch.py  polls temp signal file → same kill actions (FALLBACK)
            └── [main]   voice/loop.py  wake → STT → LLM → TTS, + follow-up window + dispatch
                    ├── voice/stt.py     RealtimeSTT + openWakeWord
                    ├── brain/llm.py     Ollama client + journal (auto-journals every think())
                    └── voice/tts.py     Kokoro British TTS (STOP barge-in via poll)
            └── agents/          Claude headless dispatch + budget + notify (Phase 2)

state.py        shared STOP event + SIGNAL/JOURNAL paths
launcher.py     GPU detect + role assign
voice/gpu.py    torch.cuda.is_available() gate
killswitch.ahk  OPTIONAL legacy hotkeys (F9/F10/F11) — not needed anymore
```

Kill actions live once in `killswitch.py` (`do_stop/do_forget/do_reload/do_exit`) and are
called by BOTH `hotkeys.py` and the file watcher. None call `llm.think()` (rule #1).

---

## OUTSTANDING: push to GitHub (not done — no remote yet)

All work is committed **locally only** (latest `3111d66`). There is **no git remote** and
**no `gh` CLI** on this machine, so nothing has been pushed. To get it on GitHub:

1. Install GitHub CLI: `winget install --id GitHub.cli`
2. Close + reopen the terminal, then `gh auth login` (GitHub.com → HTTPS → browser login).
3. From `C:\Users\NEILG\Desktop\Jarvis`:
   ```powershell
   gh repo create jarvis --private --source . --remote origin --push
   ```
   (or make an empty repo on github.com, then `git remote add origin <url>` + `git push -u origin main`)

Until then commits live only on this disk — back up before any risky changes.

---

## NEXT STEP (UPDATED session 2 — start here)

**Nothing from session 2 is voice-tested on hardware.** Priorities:
1. **Voice-test the rewritten follow-up window** (loop.py/stt.py): reply within 10s w/o wake word;
   F9 during the follow-up wait → drops out immediately; 10s silence → back to wake. **Watch console
   for `[stt] follow-up abort failed`** — if seen, `recorder.abort()` isn't in your RealtimeSTT; tell me.
2. **Routines:** say `"when I launch valorant, say Launching, sir."`, then `"launch valorant"` → should
   speak it; `"list routines"` reads them back; check seeded routines exist (startup prints count).
3. **Dispatch:** `.env` set `CLAUDE_BIN` (full path; claude NOT on PATH) + `CLAUDE_AUTH_MODE=subscription`;
   `"Claude, create hello.txt that says hi"`. Startup should print `auth=subscription`.
4. **Search:** `"search the web for X"` (DuckDuckGo); for AI routing add `GEMINI_API_KEY` or `GROK_API_KEY`
   to .env, then a complex query or `"ask gemini X"`.
5. If green → **Phase 4** (file access + screen) is the next build.

### Old next-steps (still valid for the basics)

1. **Re-test kill switches with the new in-process hotkeys** (no AHK):
   - Close any AHK tray icon. `python jarvis_phase0.py`.
   - Confirm startup prints `[hotkeys] global hotkeys active — F9=STOP F10=FORGET F11=EXIT`.
   - F9 mid-speech → cuts off (this is the bug we fixed — verify it actually works now).
   - F10 → "Working memory wiped, sir..."  ·  F11 → "Shutting down, sir." + exits.
   - If hotkeys don't fire over a fullscreen game, run the terminal **as Administrator**.
2. **Test Phase 1 Part B** (follow-up window): ask something, then reply within 10s WITHOUT
   "Hey Jarvis" → should answer; wait 10s silent → returns to wake detection.
3. **Test Phase 2** (Claude dispatch): `pip install python-dotenv winotify keyboard`;
   `copy .env.example .env`; set `ANTHROPIC_API_KEY` + `CLAUDE_BIN` (full path). Say
   "Claude, create hello.txt that says hi" → ack now, "Done, sir." + toast later. Set
   `JARVIS_BUDGET_USD=0` to confirm refusal.
4. **If 1–3 pass → commit**, then start **Phase 3**.
5. Independent anytime: **install CUDA torch** for GPU speed —
   `pip install torch --index-url https://download.pytorch.org/whl/cu124`.

---

## Hard rules (never violate — from CLAUDE.md)

1. Kill paths never route through the LLM.
2. Never send mouse/keyboard input into Valorant (Vanguard anti-cheat).
3. Never commit secrets — API keys in `.env` (gitignored).
4. Don't trust memory for RealtimeSTT / Kokoro APIs — verify or isolate + flag.
5. Mute mic while TTS plays.
6. Web search is gated — never in default toolset.
7. Plan before coding; commit when a phase works; stop after each phase.
8. **Jarvis may NEVER touch its own project files** (`C:\Users\NEILG\Desktop\Jarvis\` + subfolders).
