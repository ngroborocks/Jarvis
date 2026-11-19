# Jarvis

A local-first, voice-driven assistant. Quick start: run `run_me.ps1` from the repo
root (see the [top-level README](../README.md)). Full design rationale:
[`docs/BUILD_SPEC.md`](../docs/BUILD_SPEC.md). The sections below are the build log,
phase by phase.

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

### Phase 1 Part B — Follow-up window

After Jarvis speaks, the mic stays hot for `FOLLOW_UP_TIMEOUT` (5s, in `voice/loop.py`)
so you can reply **without** saying "Hey Jarvis" again. Stay quiet for 5s and it returns
to wake-word detection. The wake-word bypass (`listen_for_followup` in `voice/stt.py`) is
**flagged** — verify on hardware; see the FLAG comment there for fallbacks.

---

## Phase 2 — Claude dispatch (headless coding jobs)

Say **"Claude, build me a script that…"** and the local brain hands the job to **Claude
Code running headless** (`claude -p … --output-format json`) on a background thread. Jarvis
acknowledges immediately ("On it, sir…"), keeps listening, and announces the result when the
job finishes — spoken aloud **plus** a desktop toast and an optional phone push (ntfy).

### Setup

1. Install the new deps (already in `requirements.txt`):
   ```powershell
   pip install python-dotenv winotify
   ```
2. Copy `.env.example` to `.env` and fill it in (`.env` is gitignored — never commit it):
   ```powershell
   copy .env.example .env
   ```
   - `ANTHROPIC_API_KEY` — required.
   - `CLAUDE_BIN` — **set this** if `claude` isn't on PATH (it wasn't during the build);
     use the full path to `claude.cmd` / `claude.exe`.
   - `JARVIS_BUDGET_USD` — daily spend cap (default 5.00). Dispatch refuses past it.
   - `NTFY_TOPIC` — optional; set to push "done" notifications to your phone via ntfy.sh.

### How it works

| Piece | File |
|---|---|
| Config / secrets from `.env` | `agents/config.py` |
| Daily USD budget ledger + cap | `agents/budget.py` (`agents_budget.json`, gitignored) |
| Notify-on-done (desktop + phone) | `agents/notify.py` |
| Headless `claude -p` dispatch | `agents/dispatch.py` |
| "Claude, …" trigger in the loop | `voice/loop.py` |

The Supervisor prints dispatch status at startup (model, whether the API key is set, today's
spend vs. budget). Budget is checked **before** spend; cost is read from the job's
`total_cost_usd` and recorded **after**. `CLAUDE_MAX_TURNS` is a coarse per-job bound.

### Testing Phase 2

```powershell
python jarvis_phase0.py
# Say: "Hey Jarvis" … then "Claude, create a file hello.txt that says hi"
# Expect: immediate "On it, sir…", then later a spoken "Done, sir." + a desktop toast.
```

To test budget refusal, set `JARVIS_BUDGET_USD=0` in `.env` → dispatch should decline.

Dispatched jobs run in `CLAUDE_WORKDIR` (default `~\jarvis_jobs`, created on first
run) — **never** inside the Jarvis project folder. Dispatch refuses if you point
`CLAUDE_WORKDIR` inside the Jarvis project folder (rule #8).

### Self-modification protection (rule #8)

Jarvis must never edit its own source. Three layers enforce it:
software guards in `security/paths.py` (always on), the safe dispatch workdir
above, and an **optional OS-level ACL lock** you apply by hand:

```powershell
# After a dev session — make the project read-only for your user:
powershell -ExecutionPolicy Bypass -File .\scripts\lock_jarvis_folder.ps1
# Before you (or a Claude Code job) intentionally edit the project — unlock:
powershell -ExecutionPolicy Bypass -File .\scripts\unlock_jarvis_folder.ps1
```

The lock denies write/delete for your Windows user, so **you can't edit the
project while it's locked either** — always unlock before making changes. The
Supervisor never toggles the ACL automatically.

---

## Phase 3A — Routine engine + tool registry

Deterministic, taught rules of the form `trigger phrase -> actions`, intercepted
**before** the LLM so they fire exactly (never improvised). Routines persist to
`routines.json` and **survive FORGET** (only conversation memory is wiped).

**Teach by voice** (structured grammar so a misheard phrase can't create junk):

| Say | Effect |
|---|---|
| "when I launch valorant, say Launching, sir." | new routine, auto-named from the trigger |
| "create routine stream when I start streaming, say Going live, sir." | new named routine |
| "add to stream, say Chat is open, sir." | append an action to `stream` |
| "list routines" / "what routines do you have" | read back routine names |
| "delete routine stream" | remove it |

Then just say the trigger phrase ("…launch valorant…") and the routine fires.

**Tool registry** (`tools/registry.py`) is the single chokepoint for every
capability. Gated tools (web search — rule #6) can't run without an explicit
opt-in, enforced by construction. Phase 3A ships a safe `say` built-in; the
external tools (browser, OBS, app launch, web search) land in 3B/3C.

Run the unit tests (pure-Python, no hardware):

```powershell
python -m tests.test_phase3a
```

---

## Phase 3B/3C — Tools + the livestream chain

External capabilities, each isolated behind its module and **lazily imported** so
a missing optional package never breaks the voice stack — the tool just reports
it. Registered at startup by `tools/bootstrap.py`.

| Tool | Module | Notes |
|---|---|---|
| `launch_app`, `launch_valorant` | `tools/launch.py` | Launch only — never sends input into the game (rule #2) |
| `obs_start_stream`/`obs_stop_stream`/`obs_scene` | `tools/obs.py` | obs-websocket v5; set `OBS_PORT`/`OBS_PASSWORD` in `.env` |
| `open_url`, `open_twitch_chat` | `tools/browser.py` | Playwright persistent profile; falls back to default browser |
| `web_search` | `tools/websearch.py` | **GATED** (rule #6) — only via explicit "search the web for…" |
| `start_stream` | `tools/streaming.py` | The chain: Valorant + OBS + Twitch chat |

**Seeded routines** (added on first run, your edits win): *"start my stream"* →
`start_stream`; *"launch valorant"* → launch + open Twitch chat.

**Web search is gated:** it only fires on phrases like *"search the web for …"*,
*"look up …"*, *"google …"* — never in normal conversation.

**Smart search routing:** a *simple* question (*"what's the capital of Peru"*)
goes to DuckDuckGo (free, no key). A *complex* one (comparisons, *"why/how"*,
recency) is routed to a web-grounded AI — **Gemini or Grok** (`AI_SEARCH_PROVIDER`
in `.env`, with `GEMINI_API_KEY` / `GROK_API_KEY`). No key → it stays on
DuckDuckGo. You can force a provider by saying *"ask gemini …"* or *"ask grok …"*.
The classifier (`tools/search_router.py`) is a cheap heuristic — no model call
just to decide whether to call a model.

Install the optional tool deps:
```powershell
pip install playwright obsws-python
playwright install chromium
```
Configure `.env` from `.env.example` (OBS port/password, Valorant launch path,
Twitch chat URL, browser profile dir).

---

## Phase 4 — Screen, File Access & Local System Control

### Phase 4A — File search, read, open, summarize

Trigger phrases (intercepted before the LLM):

| Say | Action |
|---|---|
| "find my budget spreadsheet" | name + content search across Desktop/Docs/Downloads/projects |
| "open my trading bot project" | `os.startfile` — opens in default app |
| "what does my readme say" | read + LLM summary |
| "summarize my notes.txt" | same |

Rule #8 enforced on every file operation — the Jarvis project folder is refused.
Content search uses `ripgrep` when available, pure-Python fallback otherwise.

### Phase 4B — File index + inbox watcher + Claude hand-off

- **Background index** (`tools/file_index.py`): rebuilt every 24h (daemon thread started at supervisor startup); `"refresh your file index"` triggers an on-demand rebuild.
- **Inbox watcher** (`tools/inbox.py`): drop a file into `~/Desktop/jarvis_inbox/`; say *"read what I just dropped in"* → Jarvis summarizes it. Uses `watchdog` for real-time detection (falls back to on-demand polling if missing).
- **Claude hand-off**: *"work on my trading bot project"* → searches for a matching folder → dispatches a Claude Code job with that dir as the workdir. Refuses if the folder is inside the Jarvis project (rule #8).

### Phase 4C — Screen capture + background input injection

- **Screen capture** (`tools/screen.py`): *"take a screenshot"* saves to `%TEMP%\jarvis_screenshots\latest.png`; *"what's on my screen"* / *"describe my screen"* sends it to Gemini Flash for a spoken description (needs `GEMINI_API_KEY`). Uses `mss` (pip install mss), falls back to Pillow.
- **Input injection** (`tools/input_inject.py`): window-targeted keystrokes/typing via `pywinauto` — never moves your physical cursor. **Valorant/Vanguard/Riot Client are hard-blocked** (rule #2).

Install optional deps:
```powershell
pip install mss Pillow watchdog pywinauto
```

---

## Phase 5 — JARVIS HUD (full instrument dashboard)

A full-screen, borderless, always-on-top cyan-on-black operations console. It
runs as a **separate process** and reads a JSON state file the voice loop writes
on every state change (`ui/state_bus.py`), so a UI crash can never affect the
always-on voice stack — and Phase 7 can reuse the same contract over a bridge.
The voice loop only *writes* tiny state updates; it never imports pygame.

**Layout** (all panels in `ui/panels.py`, the sphere in `ui/particles.py`):
- **Top bar:** J.A.R.V.I.S title; ONLINE/SECURE/ENCRYPTED/AUTO-LOG chips (ONLINE
  reflects real voice-loop liveness — state file fresh < 3s); live clock + date,
  location (`JARVIS_LOCATION`), and session uptime.
- **Center:** particle sphere with rotating ring outlines. Calm when idle, pulses
  with the **real mic level** when listening, turbulent when thinking, pulses with
  the **real TTS amplitude** when speaking; spin scales with **real tokens/sec**.
- **Left — SYSTEM VITALS:** animated gauges with live values — NEURAL CORE (CPU%),
  MEMORY (RAM% + VRAM), LATENCY (last turn ms), SIGNAL (mic level), THERMAL (GPU
  °C), THROUGHPUT (tokens/sec). Real sources via `ui/sysstats.py` (psutil +
  nvidia-smi); missing sources show `n/a`.
- **Left lower — TELEMETRY:** scrolling, timestamped feed of real pipeline events
  (wake, transcription, dispatch, replies).
- **Bottom-right:** radar sweep with blips on real voice activity, plus a live
  audio waveform.
- **Bottom center:** PRIMARY OBJECTIVE bar (DISPATCH ACTIVE during a job, else
  STANDBY) and the fading conversation display (last You / Jarvis lines).
- **Whole screen:** grid ticks + corner brackets framing.

**Real data sources:** CPU/RAM (`psutil`), GPU temp/VRAM (`nvidia-smi`), tokens/sec
& latency (Ollama `eval_count`/`eval_duration`/`total_duration`, captured in
`brain/llm.py`), mic level (`voice/audio_level.py`, isolated), TTS amplitude
(`voice/tts.py`), telemetry events + clock (real).

Install the two deps:
```powershell
pip install pygame psutil
```

### Running Phase 5
Set `JARVIS_UI=on` in `.env`, then:
```powershell
python jarvis_phase0.py
```
Or run the HUD standalone (useful for tuning) while the assistant runs elsewhere:
```powershell
python -m ui.overlay
```
`ESC`/`Q` closes the overlay (the voice stack keeps running). Tunables in `.env`:
`JARVIS_UI_FPS`, `JARVIS_UI_PARTICLES`, `JARVIS_UI_MONITOR`, `JARVIS_LOCATION`. If
`pygame` isn't installed the overlay prints a pip hint and exits; if the state
file goes stale the HUD shows `LINK LOST`. The voice stack never imports pygame,
so none of this can affect it.

---

### Phase 0 — Flagged for hardware testing

The fast-moving voice libraries are isolated behind single factory functions and
should be confirmed on Neil's machine:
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

---

## Phase 5 v3 — cinematic HUD + voice/stability upgrades (2026-06-10)

- **HUD redesign**: top status bar with CPU/RAM/GPU pills, COMM LOG chat
  bubbles, SYSTEM VITALS ring gauges (incl. GPU utilization), PROXIMITY radar,
  PROCESSES mini task-manager (top 5 by CPU), bottom dock with live waveform,
  neutron-star orb (nucleus + counter-rotating shells + electron orbits),
  neural-lattice background, boot/bloom animations, scanlines. 60 fps; all
  system polling moved off the render thread (fixes the visible hitching).
- **Voice**: TTS defaults to the Edge neural voice `en-GB-RyanNeural`
  (`JARVIS_TTS_BACKEND=edge`), falling back to local Kokoro automatically when
  offline. STT defaults to `small.en` + float16 on GPU (`JARVIS_STT_MODEL`,
  `JARVIS_STT_SILENCE`).
- **Stability**: one bad turn can no longer kill the session (per-turn error
  containment; a dead Ollama is announced, not fatal). The Supervisor
  auto-starts Ollama at boot if it's down (`OLLAMA_BIN` to override the path).
- **Kill switches (F5–F8)**: `F5` STOP · `F6` FORGET · `F7` spoken EXIT ·
  `F8` INSTANT EXIT from any application (kills the overlay child too).
  In the overlay window: `F11` toggles fullscreen/windowed, `ESC`/`Q` closes it.

Test: run, watch the boot animation, say "Hey Jarvis — what time is it?",
check the PROCESSES panel populates, press F8 from another window.

## Phase 6 — Deep Learning Mode ("Jarvis, learn X")

- Say **"learn about X"** / "study X" — a background research agent generates
  sub-queries (local LLM), searches (Grok/Gemini if keyed, DuckDuckGo free),
  summarizes, embeds (Ollama embeddings; hashing fallback offline) into
  `memory/topics/<slug>/` (gitignored). Progress drives the HUD objective bar.
- **"what do you know about X"** — overview from the topic store.
  **"learning progress"** — status of all topics. **"pause/resume learning"**.
  STOP (F8) also pauses; runs resume from their checkpoint.
- Any later question that names a learned topic is answered by **RAG** over the
  topic store via the local model.

Test: "learn about coffee roasting" → wait a few minutes → "what do you know
about coffee roasting", then "how is the learning going".

## Phase 7 — Desktop Co-Pilot (core)

- **"how's everything" / "status report" / "morning briefing"** — a spoken
  cross-source briefing: system load/temps, top processes, storage, agent
  budget, job-sandbox activity, learning status. Sources are pluggable
  (`copilot/sources.py`); a missing key just skips that section (calendar,
  email, Spotify, Steam are clean stubs until keys are added).
- **Proactive daily briefing**: set `JARVIS_BRIEFING_TIME=08:30` in `.env`.
- All sources are read-only (Phase 7 hard rule).

Test: say "status report"; set `JARVIS_BRIEFING_TIME` a minute ahead and wait.

## Long-term Vault (tier-three memory)

The third memory tier (after working memory and the journal) is an
**Obsidian-compatible vault** of plain-markdown notes, behind one swappable
module (`memory/vault.py`). It is permanent, structured, linked knowledge — not
a session log and never reloaded into RAM; it is queried by searching files and
traversing `[[wikilinks]]`.

```
vault/
  raw/        unprocessed captures (quick dumps, working-memory summaries)
  wiki/       processed, linked notes — the durable knowledge layer
  outputs/    finished reports written back by dispatched Claude jobs
```

- **Interface:** `capture` (→raw), `promote` (raw→wiki, inserts wikilinks),
  `write_output` (→outputs), `read`, `search`, `linked`, `recall`, and a guarded
  `purge`. Everything is local file I/O — **no embeddings, no network, no API.**
- **Dispatch write-back:** every finished headless Claude job lands as a linked
  note in `vault/outputs/` (`agents/dispatch.py`).
- **Fast-lane read (no escalation):** the local model can answer from the vault
  via the `vault_search` / `vault_read` / `vault_recall` tools — pure file reads,
  so a vault lookup never spends the Claude budget.
- **Safety:** FORGET-ALL is RAM-only and never touches the vault or `journal.md`
  (`memory/forget_guard.py` declares the protected paths and is regression-tested).
  Only the guarded `vault.purge(confirm=True)` may delete the vault.
- **Tracked vs gitignored:** the vault is **tracked in git by default** (durability
  + history). To keep private notes out of the repo, gitignore `vault/` and point
  `JARVIS_VAULT_DIR` at a folder outside the repo with separate backup.

### Working-memory budget

`brain/memory_budget.py` keeps the in-RAM conversation bounded. When it exceeds
the cap (`JARVIS_WORKING_MEM_MAX_TURNS`, default **20** turns), the oldest turns
are summarized by the local model into `vault/raw/` and dropped from working
memory — falling back to plain truncation if the local model is unavailable (the
journal still holds every exchange). It never touches `journal.md` or the rest of
the vault.

## Skill tree (lazy-loaded capabilities)

`skills/<branch>/<skill-name>/SKILL.md` scaffolds the skill catalog —
**86 skills across 15 branches**. Each
`SKILL.md` has YAML frontmatter (`name`, `description`); the `description` is the
catalog one-liner the router matches against to lazy-load only the skill the
moment needs. These are **stubs** (intent + `## TODO`) — the smart lane (Claude)
handles every skill until a heavy hitter is distilled into a local specialist.

`skills/registry.py` walks the tree and reads frontmatter:

```python
from skills import registry
registry.names()      # all 86 skill names
registry.branches()   # {branch: [skill names]}
registry.get("regex").load()   # lazy-load the full SKILL.md body
```

The medical, legal, finance/money, health, and security skills (16 in total)
carry an info-only limit in their description **and** a `## Boundaries` section:
they surface and organize information and do not diagnose, prescribe, give
financial or legal advice, or perform offensive security actions.

### Running the tests

From the code dir (`...\Jarvis\Jarvis`):

```powershell
.venv\Scripts\python.exe -m tests.test_vault            # 8 vault tests
.venv\Scripts\python.exe -m tests.test_working_memory   # working-memory budget
.venv\Scripts\python.exe -m tests.test_skills           # skill registry discovery
.venv\Scripts\python.exe -m tests.test_phase3a          # existing suite
.venv\Scripts\python.exe -m tests.test_planner          # planner prototype (5 tests)
```

## Planner prototype — multi-step desktop tasks (Layer-1, opt-in)

`agents/planner.py` is a **reasoning-only** prototype that turns a spoken
multi-step task into a short ordered list of high-level **subgoals** (via the
existing smart lane) and then attempts each subgoal one at a time using **only
the existing screen tools** (`screen_describe` to perceive; `screen_click /
type / press / scroll` to act), re-reading the screen after each action to check
real progress.

- **OFF by default** (`JARVIS_PLANNER=0`). With the flag off the module is never
  used and Jarvis behaves exactly as today. This is **not** wired into normal
  command routing — it's an explicit opt-in path.
- **Honest by construction:** every action runs through the existing honesty gate
  (`dispatch/honesty.py`), so the logged/spoken status reflects what the screen
  and tools *actually* did. A subgoal that can't be reached → it **stops** and
  says so ("I'm stuck at <subgoal>, the screen shows <X>, sir") — never a faked
  completion. Even a full run reports "couldn't independently confirm" rather
  than claiming end-to-end success.
- **Guard rails:** hard caps (`MAX_ACTIONS_PER_SUBGOAL=5`, `MAX_SUBGOALS=8`); the
  honesty gate runs ungated tools only (no network/account actions).
- **Trace dataset:** each step appends `{subgoal, screen_state_summary, action,
  real_result, progressed}` to the existing trace store at
  `vault/traces/planner.jsonl` — the seed for a future grounded-executor layer.

**Verified** (offline, mocked): plan structure, honest-stop with no fabricated
success, flag-OFF inertness, and well-formed step traces.
**NOT verified / out of scope:** reliable *real* on-screen execution — that needs
the (future, data-gated) grounded executor and a live target. Don't treat this as
"it can do the task end-to-end" yet.

```powershell
$env:JARVIS_PLANNER = "1"   # enable for an experiment (default is off)
```

## Council experiment harness (offline; `experiments/council/`)

An **isolated** bench for a multi-agent planning council + a **human-graded**
trace pipeline. It is **never imported by the running app** and is gated behind
`JARVIS_COUNCIL` (default OFF) — flag off = zero effect on today's Jarvis.

- **Reasoning roles** (`agents.py`, model call injectable, **local-model-first**):
  *Decomposer* (task → ≤8 subgoals), *Plan Analyst* (critique + revised list),
  *Goal Keeper* (does a step still serve the goal?), *Strategist* (propose a plan
  modification).
- **Mechanical Verifier** (`verifier.py`) — the linchpin. Where a real check
  exists it returns ground truth (`file_exists`, `process_running`,
  `window_title`, or a `tool` check via the existing honesty gate); where none is
  possible it returns `verifiable=False, passed=None` — **never a guessed pass**.
- **Safety Guard** (`safety.py`) — runs **before any action**; blocks irreversible
  actions (purchase/send/delete/payment/install/…). In this harness a blocked
  action is **logged and halted, never auto-confirmed**.
- **Candidate traces** (`trace.py`) → `experiments/council/traces/*.jsonl`:
  `{task, subgoal, plan, action, real_result, mechanical_verified: true|false|null,
  one_line_summary}` (+ id/ts and human `verdict`/`notes`).
- **Human-grading CLI**: `python -m experiments.council.review` prints traces in
  batches of 10–20 and writes your good/bad/skip verdict back to each record. **No
  model grades success** — a model may only *mechanically pre-sort* obvious
  failures (clearly labelled, advisory).

```powershell
.venv\Scripts\python.exe -m tests.test_council     # 5 tests (offline, mocked)
$env:JARVIS_COUNCIL = "1"                            # enable the bench / review CLI
```

**Verified** (offline, mocked): structured plan, verifier honesty (no guessed
pass), safety-guard block + halt, review load/write-verdict, flag-OFF inertness.
**NOT verified / out of scope:** end-to-end task execution — that needs a grounded
executor *and* a human-graded dataset (which this harness exists to start
collecting). No training/fine-tuning code; no model-as-judge; no live-Jarvis
wiring.
