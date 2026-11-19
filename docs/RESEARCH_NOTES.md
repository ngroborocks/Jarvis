# Jarvis — Research Notes

Running log of findings, gotchas, and decisions. Newest session at the top.
Companion to `handoff.md` (which is the current-state snapshot); this file is the
historical "why" and the things we learned the hard way.

---

## Session 2026-06-16 — Vault (tier-three memory), working-mem budget, skills + flesh-out

Big session: built the long-term **vault**, a **working-memory budget**, scaffolded
**86 skill stubs**, then began turning stubs into **working skills** (notes/tasks,
news/weather/daily-brief). Three branches: `feat/vault-and-skills` (built →
**merged to main**), then `feat/flesh-skills` (batches 1–2, NOT merged).

### Vault — tier-three long-term memory (`memory/vault.py`)
- Obsidian-style tree `vault/{raw,wiki,outputs}` of plain markdown + YAML
  frontmatter + `[[wikilinks]]`. Interface: `capture/promote/write_output/read/
  search/linked/recall` + guarded `purge(confirm=True)`. **Pure local file I/O —
  no embeddings, no vector store, no network/API.** That's what lets the local
  fast lane read it (`vault_recall`) without escalating to Claude.
- **Key safety finding:** the existing FORGET-ALL path is
  `killswitch.do_forget()` → `llm.forget()` → `del messages[1:]` — a **pure
  in-RAM wipe that does NO filesystem I/O**. So the vault/journal were already
  safe; no kill-switch logic needed editing. Made it explicit + testable with
  `memory/forget_guard.py` (declares vault/journal/skills as FORGET-protected) +
  a FORGET-ALL isolation test. **Lesson:** prove the additive-only claim against
  the actual code path before assuming you must edit a safety file.
- **No PURGE existed in code** (only in docs) — added it as the additive guarded
  `vault.purge(confirm=True)` so only it can delete the vault.
- Dispatch write-back: every finished headless job lands a linked note in
  `vault/outputs/` via one call in `agents/dispatch.py::_run()` (covers both
  callers — voice loop + taskboard — behind the module boundary).
- **Decision surfaced (left to Neil):** vault tracked in git (default) vs
  gitignored for privacy. Left **tracked**.

### Working-memory budget (`brain/memory_budget.py`)
- Caps the in-RAM convo (`JARVIS_WORKING_MEM_MAX_TURNS=20`). Overflow →
  summarize oldest turns via the local model into `vault/raw/`, then drop them;
  **falls back to plain truncation if Ollama is down** (the journal already holds
  every exchange, so truncation is safe). Touches only `messages[]` + `vault/raw/`.
- **Built WITHOUT editing `brain/llm.py`**: the module imports `llm.messages` /
  `llm._mem_lock` (uses, doesn't edit) and is invoked once per turn from
  `voice/loop.py`. Collaborators (summarizer/capture/lock) are injectable so the
  test exercises both summarize and truncate paths offline.

### Skills scaffold (86 / 15 branches)
- `skills/<branch>/<skill>/SKILL.md` with frontmatter (`name`, catalog one-liner
  `description`) + `## TODO`. `skills/registry.py` walks the tree, parses
  frontmatter (tiny dependency-free reader — no pyyaml dep), lazy-loads bodies.
- 16 info-only skills (medical/legal/finance/money/health/security) carry a
  `## Boundaries` section.

### Flesh-out batch 1 — notes + tasks (vault-backed)
- **notes repointed** from `~/Documents/jarvis_notes.md` to the vault
  (`vault.capture`, tagged `note`). **Migration on first use**: import the legacy
  file into the vault, rename original to `.bak` (idempotent; no-op if absent) —
  so no notes are orphaned. Added an optional `tags=` arg to `vault.capture`
  (additive; default `['raw']`).
- **tasks** = one Obsidian checklist `vault/tasks.md`. `task_done` matching must
  survive STT: case-insensitive **substring** (priority `!`/`!!` stripped),
  **index** form ("mark task 2 done" / bare number), and **ambiguity** (multiple
  substring matches → read candidates, ask which, mark nothing).
- **FORGET-ALL decision (flagged for sign-off):** notes + tasks live in the
  FORGET-protected vault, so they **survive FORGET-ALL** while working memory
  does not — deliberate (durable knowledge vs conversation state).

### Flesh-out batch 2 — news + weather + daily-brief
- **weather**: keyless **Open-Meteo** (no API key, stdlib urllib) — geocode →
  current/forecast → WMO-code description. **Gated** (network); explicit voice
  trigger only.
- **news**: short brief by topic, **reusing** the DuckDuckGo fetcher already in
  `tools/websearch.py` (no new dep). **Gated**. (Instant-answers are thin for
  real headlines — flagged to swap in `ddgs` later.)
- **daily-brief**: did NOT reimplement — reused the Phase-7 briefing
  (`copilot/briefing.py`) and added `tasks`/`weather`/`news` source collectors to
  `copilot/sources.py`. tasks is always-on (reads `vault/tasks.md`); weather/news
  are **opt-in** (`WEATHER_LOCATION`/`NEWS_TOPICS`) so the always-on/scheduled
  briefing makes **no surprise network calls**.
- **Gating pattern:** external/network tools register `gated=True` and stay OUT of
  the agent's `_SAFE_TOOLS`; they run only via explicit voice fast-paths that set
  `allow_gated=True` (same mechanism as `web_search`). `daily_brief` is ungated
  (read-only assembly).

### Gotchas / lessons this session
- **Bash heredoc + apostrophes**: `python - <<'PY' … "Jarvis's" … PY` died with
  "unexpected EOF". Write the generator to a temp `.py` file (outside the repo)
  and run it instead, or avoid apostrophes in heredocs.
- **`test_phase3a` is environment-dependent**: `test_ai_search_gated_and_no_key`
  asserts NO Gemini key, but the real `.env` has one → it "fails". Not a
  regression; run with `GEMINI_API_KEY= GROK_API_KEY=` to confirm green.
- **Skill = code + doc**: a working skill is real logic in `tools/<skill>.py`
  (registered, gated if external) + a `SKILL.md` with a `tools:` frontmatter line
  linking to its registry tools + a batch test. Keeps the markdown catalog tied
  to actual implementations.
- **Discipline that held all session:** never edited `supervisor.py`,
  `killswitch.py`, or `brain/llm.py`; verified clean in each commit. Vault tests
  redirect storage via `vault.set_root(tmp)`; info-batch tests monkeypatch the
  HTTP fetchers so everything runs offline.
- Benign: git prints `LF will be replaced by CRLF` on Windows checkouts — ignore.

---

## Session 2026-06-07 — Kill switch debugging + Phase 2/4/6 specs

### Kill switch saga (the big one)
The kill switch "wasn't working." Turned out to be **three separate bugs** stacked:

1. **Encoding mismatch (signal not read).**
   - PowerShell `Out-File` (and `Out-File -Append`) default to **UTF-16LE with a BOM**.
   - `killswitch.py` read the file as UTF-8, so `"forget"` arrived as BOM + null-interleaved
     bytes and never equalled `"forget"`. No `[killswitch]` print → looked totally dead.
   - Fix: `_read_signal()` reads bytes, detects UTF-16 (presence of `\x00`), strips BOM,
     decodes tolerantly. Now handles PowerShell UTF-16, AHK UTF-8, and manual edits.
   - Lesson: when manually testing, always `Out-File -Encoding utf8`.

2. **`sd.get_stream()` is not a valid post-`sd.play()` API (STOP didn't cut speech).**
   - We tried polling `sd.get_stream().active` to interrupt playback. `sd.get_stream()` only
     works **inside a PortAudio stream callback**; called after `sd.play()` it returns `None`.
   - So the while-loop never executed and audio always played to completion. STOP set the
     event and printed, but you still heard the full sentence.
   - Fix: compute segment duration from sample count (`len(arr) / 24000`) and poll
     `STOP.is_set()` every 50 ms via `time.monotonic()` until done. Cuts within ~50 ms.

3. **No process-exit path.** STOP only set a `threading.Event`; nothing killed the process.
   - Added an `exit` signal + `os._exit(0)` (hard kill — terminates all threads, including
     RealtimeSTT's child process; the resulting `BrokenPipeError` on shutdown is harmless).

### AHK abandoned for the primary kill path
- AHK v2.0.26 IS installed. AHK debug log proved hotkeys fired and wrote the temp file
  (F9 → wrote "stop"). So the AHK side worked.
- But: original `Ctrl+Alt+Space` / `Ctrl+Alt+Shift+K` combos appeared blocked/unreliable; the
  2-second hold on FORGET kept returning early because the key was released too soon
  (`KeyWait("k","T2")` returns true = "tapped, ignore").
- Switched AHK to plain **F9/F10/F11** and removed the hold — F9 confirmed working in the log.
- **Decision:** the AHK→tempfile→Python chain has too many failure points (path, encoding,
  timing, focus). Moved hotkeys **in-process** using the `keyboard` PyPI lib (`hotkeys.py`).
  - `keyboard.add_hotkey('f9', ...)` runs callbacks in keyboard's own listener thread →
    independent of the LLM (satisfies rule #1; Ollama calls are I/O-bound and release the GIL).
  - speak-ing callbacks (F10/F11) are spawned on a short thread so a spoken confirmation can't
    block the next hotkey.
  - `killswitch.ahk` kept as optional fallback; file watcher kept for manual testing.
  - **Caveat:** `keyboard` global hooks may not fire over a fullscreen/elevated app (Valorant)
    unless the Python terminal runs **as Administrator**.

### Other changes this session
- **Barge-in clarification:** "cut off Jarvis" = the STOP hotkey, NOT talking over him. True
  voice barge-in needs the mic live during TTS (conflicts with rule #5: mute mic while
  speaking). Deferred to a later phase.
- **More time to respond:** `FOLLOW_UP_TIMEOUT` 5 → 10 s; STT `post_speech_silence` added at
  1.3 s (was RealtimeSTT default ~0.7 s, which cut Neil off mid-pause).
- **Journaling confirmed automatic:** every `llm.think()` appends both turns to `journal.md`.
  No command needed. reload/dispatch/STOP bypass `think()` so they are NOT journaled (rule #1).
- **`claude` CLI not on PATH** anywhere (npm global, LOCALAPPDATA, `.local`, `.claude`). It's
  bundled in the VS Code extension. Phase 2 needs `CLAUDE_BIN` set to the full path in `.env`.

### CLAUDE.md spec additions (docs only, no code)
- **Phase 4 expanded** → "Screen, file access & local system control": file search (filename/
  ext/content via ripgrep or Windows index/recency/location), open-in-app, read+summarize,
  hand-off to a Claude coding agent, watched `inbox\` folder, **confirm-before-write safety**,
  background-refreshed local file index. Cross-links to Phase 6 ingestion.
- **Phase 6 added** → "Deep Learning Mode" ("Jarvis, learn X"): background research agent →
  chunk into local vector store (`ChromaDB`/`FAISS`) at `memory/topics/<topic>/` → RAG Q&A;
  progress % to state JSON for the HUD bar; STOP pauses + resumes from checkpoint; FORGET does
  NOT wipe topics; topic store gitignored (can be large); optional PDF ingestion via inbox.
- **HARD RULE #8 added** (top of CLAUDE.md + echoed in Phase 4): Jarvis may NEVER read/edit/
  move/delete/touch files inside `C:\Users\NEILG\Desktop\Jarvis\` (its own project). Refuse
  any such request regardless of phrasing; not overridable at runtime.

---

## Earlier sessions (Phase 0 → Phase 2 build) — condensed

### Phase 0 hard-won fixes
1. **Wake word backend:** bare `wake_words="jarvis"` implies Porcupine (paid key). Use
   `wakeword_backend="openwakeword"` with the bundled `hey_jarvis` model.
2. **CUDA gate:** nvidia-smi seeing the 4070 Ti ≠ torch can use it. `voice/gpu.py`
   `resolve_device()` checks `torch.cuda.is_available()` and falls back to CPU.
3. **DNS for huggingface.co** returned SERVFAIL on the router. Switched Ethernet adapter
   (InterfaceIndex 9) to Cloudflare 1.1.1.1 / Google 8.8.8.8.
4. **RealtimeSTT deps:** newer versions don't bundle `faster-whisper` / `silero-vad` — install
   separately. `silero-vad` as a pip package avoids torch.hub's interactive "trust repo?" prompt.
5. **torch is CPU-only** still — voice runs on CPU (works, slower). For GPU:
   `pip install torch --index-url https://download.pytorch.org/whl/cu124`.
6. **cpython-314 pyc files** present — something ran under 3.14 once. venv is 3.11; activate it.

### Phase 2 design (Claude dispatch)
- HYBRID per CLAUDE.md: local model always-on; heavy coding jobs → `claude -p` headless.
- `agents/dispatch.py` shells out with `--output-format json` on a bg thread (non-blocking).
- Budget: parse `total_cost_usd`, accumulate in `agents_budget.json` (daily reset), refuse
  past `JARVIS_BUDGET_USD`. `CLAUDE_MAX_TURNS` is a coarse per-job bound.
- Headless has no human approver → `CLAUDE_PERMISSION_MODE` (default `acceptEdits`).
- Optional notify-on-done: winotify desktop toast + ntfy phone push (stdlib urllib).
- All optional deps guarded so Phase 0/1 import even before `pip install`.
