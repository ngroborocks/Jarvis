# CLAUDE.md — Project Jarvis

Persistent build instructions for Claude Code. Read this fully at the start of every session.
This is a **phased** build: do only the phase I name, then stop for me to test on hardware.

**Addressing Neil:** every Claude Code message that addresses Neil starts with
"Mr.bird". (This is for Claude Code chat replies only — the Jarvis VOICE
persona still addresses him exclusively as "sir"; see Decisions.)

---

## What we're building

A local-first, voice-driven assistant for Neil. Always-on local brain handles wake word,
conversation, and voice; heavy coding/agent jobs are dispatched to Claude Code headless. It
can drive apps that have no API, learn routines, and be killed instantly.

## Decisions (already made — don't re-litigate, but tell me if one looks wrong)

- **Heavy agent jobs:** HYBRID. Local model is the always-on brain; dispatch big coding tasks
  to Claude Code / Claude Agent SDK headless.
- **Agent model:** ALL Claude agent dispatches use **Opus**, not Sonnet. Dispatched jobs are
  rare, high-stakes coding/agent tasks where quality matters more than per-token cost, so they
  always run on the most capable model. (Set `CLAUDE_MODEL` to an Opus id in `.env`.)
- **AI search keys (two, different purposes):**
  - `GEMINI_API_KEY` — lighter, faster research queries and screen-describe (vision).
  - `GROK_API_KEY` — deep research mode (Phase 6), where thoroughness beats speed.
- **Local model:** start with `llama3.1:8b` via Ollama. (Easy to swap later.)
- **Brain routing:** the local model is NOT the only decision-maker. A router
  classifies each utterance and sends simple turns to the fast local lane and
  complex/ambiguous/multi-tool turns to Claude. See the **Brain Routing** section.
- **Computer control:** macro-free perceive→reason→act loop — see the
  **Computer Control Loop** section. UI Automation (pywinauto/UIAutomation)
  first, vision + pyautogui fallback; Claude computer-use is the default screen
  reasoner, with a local VLM selectable in `.env` and a force-local switch.
- **Persona:** concise, dry, helpful — "Jarvis." Addresses Neil ONLY as "sir" — never by name and never in the third person (the speaker IS Neil; an earlier "occasionally 'Neil' for emphasis" instruction made the 8B model talk about Neil like a separate person). No markdown/lists/emojis in spoken replies.
- **OS:** Windows (kill switches via AutoHotkey v2).
- **Language:** Python 3.11+.

## Architecture

Everything runs under one **Supervisor** process that owns all children and holds the kill
paths. Children: voice loop (wake/STT/TTS), local LLM client, tool router, agent dispatch.

## Brain Routing v2 — DECISION RECORD (2026-06-10)

The "disconnect" problem: keyword triggers were the ONLY path from speech to
tools; anything that missed them fell to a chat-only LLM that could merely TALK
about acting. Options evaluated with Neil:

- **A. Local function calling (CHOSEN — built).** The local model gets the safe
  tool registry as function schemas via Ollama tool calling; it either chats in
  persona or returns a tool call that executes through the same gated registry.
  Pros: local/free/private, natural phrasing, one brain for chat+action, gates
  enforced by the registry not the model. Cons: 8B aim is ~85-90%; +1-2s on
  tool turns. Implementation: `brain/agent.py`; keyword triggers remain as the
  deterministic fast path and always win over the model.
- **B. Smart lane to Claude (PLANNED, stacks on A).** Router escalates complex/
  multi-step/ambiguous turns to Claude with the same tool schemas. Pros: real
  planning. Cons: cloud, cost, latency, privacy; needs an interactive tool loop
  (current dispatch is fire-and-forget). Build after A proves out.
- **C. Bigger/better local model (TRY VIA .ENV).** Family beats size for tool
  accuracy: prefer `qwen3:8b` (same VRAM class as llama3.1:8b, much better
  function calling) before reaching for 14B (~9.3GB q4 — tight beside Whisper
  on 12GB). Swap with `OLLAMA_MODEL` in .env after `ollama pull qwen3:8b`.
- **D. Fuzzier keyword matching (REJECTED).** Whack-a-mole; never handles novel
  phrasing or argument extraction.
- **No local Claude.** Claude (incl. Haiku) has no released weights and cannot
  run locally, period. Claude-quality locally = bigger open models; Claude
  itself = option B's cloud lane.

## Brain Routing — tiered intelligence

The local model (`llama3.1:8b`) is fast but limited. It must NOT be the only
decision-maker for understanding intent and choosing tools. Use a router that
classifies each user utterance and sends it to the right brain:

- **FAST LANE (local `llama3.1:8b`):** simple chat, acknowledgements, quick factual
  replies, reading back data. Instant, free, private.
- **SMART LANE (Claude, via the existing dispatch/API path):** anything requiring
  real reasoning, multi-step tool planning, ambiguous intent ("sort out that thing
  from earlier"), or chaining several actions. Claude decides WHAT to do and which
  tools to call; the result is spoken back in Jarvis's voice.
- **The router** is a lightweight intent classifier: a fast local-model call ("is
  this simple chat or a complex task?") or rule+keyword based, escalating to the
  smart lane when confidence is low or tools are clearly needed.
- **Goal:** Neil speaks naturally and casually; Jarvis figures out intent and
  executes WITHOUT needing exact command phrasing. Natural language in, correct
  action out.
- **Cost control:** the smart lane uses the Claude budget cap already in place.
  Simple turns stay local and free; only genuinely complex requests spend API
  tokens.
- **Privacy:** smart-lane requests send that utterance to Claude's API (cloud); the
  fast lane stays fully local. A setting lets Neil force fully-local mode (no smart
  lane) when desired.
- **Optional middle lane:** allow a larger LOCAL reasoning model (e.g. a 14B–32B
  model via Ollama) for users who want more local intelligence without going to
  the cloud — selectable in `.env`.

## Autonomous Task Execution

The WHAT layer. For compound goals, the step-planner (`brain/planner.py`) turns
a spoken goal into a JSON step list executed through the gated registry; heavy
jobs go to the autonomous task board (`agents/taskboard.py` — Claude manager
with sub-agents, HUD progress, budget watcher). Both decide WHAT to do. HOW each
on-screen step is physically performed is defined by the **Computer Control
Loop** (next section) — that loop is the executor for autonomous tasks. Known
routines short-circuit it for speed.

## Computer Control Loop (perceive → reason → act)

Jarvis controls THIS computer only — all input/screen actions are local and
never leave the machine. It executes tasks through a repeating loop rather than
fixed macros:

1. **HEAR** — natural-language request from Neil.
2. **REASON** — the smart lane (Claude) interprets intent and plans the next
   concrete action given the current screen + available tools.
3. **PERCEIVE** — capture a screenshot (`screen_capture`, already a tool) and
   analyze it: what app is focused, what UI elements/text are visible, where
   they are.
4. **ACT** — perform ONE action: move/click the mouse, type text, keypress,
   scroll, launch/focus an app.
5. **VERIFY** — screenshot again; confirm the action had the intended effect by
   comparing before/after.
6. **LOOP** — repeat 3-5 until the task completes, or pause and ask Neil if
   stuck, ambiguous, or about to do something irreversible.

Two control layers (try precise first, fall back to general):

- **LAYER 1 — UI Automation (preferred):** read the Windows UI element tree via
  pywinauto / UIAutomation and interact with controls directly (click button by
  name, set field text). Fast, reliable, exact. Used whenever the target app
  exposes its UI.
- **LAYER 2 — Vision fallback (universal):** when an app has no accessible UI,
  screenshot + a vision model locates elements by pixel coordinates, then
  pyautogui moves the real cursor and clicks/types. Works on ANY app because it
  "sees" the screen like a human. This is the general macro-free path.

Vision/reasoning model for the loop:

- **Default smart lane:** Claude computer-use (cloud) for screen understanding +
  action planning — the most reliable at "find the element and decide the
  click."
- **Local option:** a local vision model (e.g. a small VLM via Ollama)
  selectable in `.env` for fully-local operation, with a documented
  accuracy/speed tradeoff (weaker at precise UI grounding).
- The force-local switch disables cloud screen-reasoning; in that mode the loop
  uses Layer 1 (UI Automation) plus the local VLM only.

Safety (hard rules for computer control):

- **Confirm gate** before any irreversible/destructive/external action (delete,
  send, post, pay, overwrite, purchase). Read/navigate/open are autonomous.
- **Self-modification rule absolute:** the loop must refuse to act on any window
  or file inside the Jarvis project folder.
- **STOP kill switch (F5)** must instantly halt the loop mid-task, including
  aborting any in-progress mouse/keyboard action.
- **Telemetry:** every action (what it clicked/typed and why) is written to the
  telemetry feed so Neil sees exactly what it did on screen.
- **Rate-limit/guard:** a max-actions-per-task ceiling so a confused loop can't
  spam clicks; on hitting it, Jarvis stops and asks.
- **Window-targeted injection:** input injection targets specific windows where
  possible (Phase 4 background injection) so it doesn't fight Neil's physical
  mouse; full-cursor control only when necessary.

New dependencies (add to requirements + `.env.example`, all degrade gracefully
if absent): `pyautogui` (mouse/keyboard), `pywinauto` or `uiautomation` (UI
tree), plus the existing `screen_capture` tool.

**Integration:** this loop IS the executor for **Autonomous Task Execution**
(section above) — the planner decides WHAT, this loop does the HOW on screen.
Known routines still short-circuit it for speed.

## HARD RULES (do not violate)

1. **Kill switches never route through the LLM.** The Supervisor handles them directly so they
   work even if the model is busy or hung.
2. **Never send mouse/keyboard input *into* Valorant** (Vanguard anti-cheat). You may launch the
   game and drive OBS/browser only.
3. **Never commit secrets.** API keys live in `.env` (gitignored). Read them at runtime.
4. **Don't trust your memory for fast-moving voice libraries** (RealtimeSTT, Kokoro). Verify
   calls against current docs, or isolate them behind a function and flag them for Mick to test.
5. **Mute the mic while TTS is playing** (or the wake word triggers on Jarvis's own voice).
6. **Web search is gated:** never in the default toolset; only on an explicit trigger.
7. Plan before coding; commit when a phase works; **stop after each phase**.
8. **Jarvis may NEVER touch its own project files.** The protected path is
   `C:\Users\NEILG\Desktop\Jarvis\` and all subfolders. Jarvis must not read,
   edit, move, delete, or otherwise access any file inside that path — whether
   triggered by voice command, agent instruction, or any other means. If Neil
   asks Jarvis to work on, open, edit, or search a file inside that path, Jarvis
   must refuse and explain why. This rule cannot be overridden at runtime.

   **Enforcement:** the Jarvis project folder is protected at three layers:
   - **OS level:** Windows ACL sets the Jarvis folder to read-only for the
     runtime user account when Jarvis is running. (Applied manually via
     `scripts/lock_jarvis_folder.ps1`; undo with `scripts/unlock_jarvis_folder.ps1` —
     the Supervisor does not auto-toggle it, since a crash could leave it in an
     unpredictable state and the runtime and dev user are the same account.)
   - **Supervisor level:** `security/paths.py` maintains the protected root and
     exposes `is_protected_path()` / `check_command_safety()` / `assert_safe_workdir()`
     (re-exported from `supervisor.py`). Any tool call, file path, or shell command
     that targets those paths is intercepted before execution.
   - **Agent level:** any Claude Code dispatch (Phase 2+) is launched with a
     working directory explicitly set OUTSIDE the Jarvis folder
     (`CLAUDE_WORKDIR`, default `~\jarvis_jobs`) — dispatch refuses if it ever
     points inside the protected folder, so a job physically cannot edit Jarvis's
     own source.

## Components

- **GPU launcher:** detect GPUs via `nvidia-smi`; assign roles (1 card = shared; 2+ = biggest
  card runs LLM, smallest runs voice stack). Auto-adapts when cards are added.
- **Voice:** wake word (openWakeWord / "Hey Jarvis") → faster-whisper STT → LLM → Kokoro TTS,
  streamed, with barge-in interruption.
- **Brain:** Ollama client, persona system prompt, working memory in RAM.
- **Memory (three tiers):** working (RAM, wiped by FORGET, appended to `journal.md`) ·
  routines/skills (persistent config, NOT wiped by FORGET) · optional long-term vector store.
- **Agent dispatch:** fire headless Claude Code jobs; notify-on-done hook (desktop + optional
  phone via ntfy/Pushover); budget cap so runaway jobs can't rack up cost.
- **Tools:** Playwright (browser), obs-websocket (OBS), gated web search, screen capture,
  background/window-targeted input injection for no-API apps.
- **Routines:** named rules like `on launch_valorant → also open_twitch_chat`; teaching a step
  appends to the routine; persists across FORGET.
- **Kill switches:** STOP (`Ctrl+Alt+Space`, interrupt + cut speech, keep memory) ·
  FORGET-ALL (hold `Ctrl+Alt+Shift+K` 2s, wipe working memory, keep journal+routines) ·
  optional PURGE (guarded, deletes journal + long-term + cuts network).

## Build phases — do ONE per session, then stop

- **Phase 0 — Talk loop + GPU launcher.** Foundation: wake → STT → LLM → TTS, plus auto-detect
  launcher. Use the provided `jarvis_phase0.py` as the starting point. Set up repo + `.gitignore`.
- **Phase 1 — The brakes.** Supervisor + both kill switches + `killswitch.ahk` + journal +
  "reload from journal." Build before giving it any real power.
- **Phase 2 — Claude dispatch.** Headless coding-job dispatch + notify-on-done + budget cap.
  API key from `.env`.
- **Phase 3 — Tools & routines.** Playwright + OBS + gated web search + routine engine +
  the "livestream Valorant" chain. Smart search routing: simple queries → DuckDuckGo (free);
  complex/recency queries → a web-grounded AI. Phase 3 uses **`GEMINI_API_KEY`** here — the
  lighter, faster option for quick research and screen-describe (vision). (Deep research is
  Phase 6's job and uses `GROK_API_KEY` — see below.)
- **Phase 4 — Screen, file access & local system control.**

  Screen:
  - Screen capture so Jarvis can "look at" what's on the monitor.
  - Background input injection for apps with no API (window-targeted,
    never moves Neil's physical cursor).
  - Optional: virtual display/VM for isolated agent GUI work.

  File system access:
  - Jarvis can search Neil's file system when asked. Trigger phrases:
    "find my X file", "search for files about X", "open my Y project",
    "look in my documents for X".
  - Search by: filename, extension, content (full-text search via
    ripgrep or Windows Search index), recency, or folder location.
  - Can open files in the appropriate app (code files in VS Code,
    docs in Word, etc.) on request.
  - Can read file contents and summarize or answer questions about
    them: "what does my budget spreadsheet say about Q3".
  - Can hand a file off to a Claude coding agent: "Jarvis, work on
    my trading bot project" finds the relevant folder and dispatches
    Claude Code against it.
  - Watched folder: Neil can drop a PDF or document into a designated
    folder (e.g. `Desktop\Jarvis\inbox\`) and say "Jarvis, read what
    I just dropped in" — it ingests and summarizes automatically.
  - Safety: Jarvis NEVER deletes, moves, or overwrites files without
    an explicit confirmation from Neil first. Read and search are
    always safe; write/delete always requires a confirm step.
  - **HARD RULE (see rule #8):** Jarvis may NEVER read, edit, move,
    delete, or otherwise touch files inside `C:\Users\NEILG\Desktop\Jarvis\`
    (its own project folder). Refuse any request targeting that path,
    regardless of how it is phrased or who issues it.
  - File index: on first run, builds a lightweight local index of
    common locations (Desktop, Documents, Downloads, active projects
    folder). Index refreshes in the background every 24 hours or
    on demand ("Jarvis, refresh your file index").

  Integration with Phase 6 (Deep Learning):
  - Neil can say "Jarvis, learn from this folder" and it ingests
    all readable files in that folder into the topic vector store.
  - PDF files dropped in the inbox folder can be auto-ingested
    into a topic on request.
- **Phase 5 — UI overlay.** A full-screen always-on-top black window (Electron or
  Python tkinter/pygame) with:
  - **Center:** animated cyan particle sphere that pulses/reacts when Jarvis is
    listening, thinking, or speaking. Idle = slow drift. Listening = faster pulse.
    Speaking = reactive animation.
  - **Bottom center:** JARVIS logo text with neon cyan glow.
  - **Top right:** status badge showing current state (ALWAYS LISTENING / PROCESSING /
    SPEAKING).
  - **Bottom center above logo:** conversation text display — last user message and
    Jarvis reply, fading in.
  - **Top left:** HUD panel showing GPU temp, VRAM usage, active model, and current
    phase — green terminal-style monospace readout.
  - **Style:** black background, cyan (#00FFFF) primary color, translucent panels,
    no window chrome or borders.
  - The UI reads state from a small JSON file or named pipe that the Python voice
    loop writes to on each state change (listening / thinking / speaking / idle).
  - **Optional view modes (toggle).** The default is the system-vitals dashboard
    above. An optional **alternate view** swaps the panel set for other modules in
    the same cyan-on-black HUD style — e.g. a **Business view** (downloads, revenue,
    ROAS, views, ticket counts, PR status) fed by the Phase 7 co-pilot data. Toggle
    by voice ("Jarvis, show business view" / "show system view") or a hotkey. Any
    module with no connected data source simply shows "n/a" and is hidden; the
    default vitals dashboard is always available regardless of what's connected.
- **Phase 6 — Deep Learning Mode ("Jarvis, learn X").**
  When triggered with a phrase like "Jarvis, learn everything about X" or
  "Jarvis, study X":
  - Jarvis acknowledges and estimates a time range (e.g. 6-12 hours depending
    on topic depth).
  - Runs a background research agent: web searches, reads articles, follows
    references, summarizes and chunks information into a local vector store
    (e.g. ChromaDB or FAISS) stored in `memory/topics/<topic_name>/`.
  - Deep research uses **`GROK_API_KEY`** (xAI) as the primary web-grounded engine
    here — thoroughness matters more than speed for a multi-hour learning run, so
    this phase favors Grok's deep research over Phase 3's lighter Gemini path.
  - Progress is tracked as a percentage and written to the state JSON so the
    UI HUD panel can show a live progress bar (matching the reference UI image).
  - Neil can ask questions about the topic at any time during or after learning —
    Jarvis does RAG (retrieval-augmented generation) against the local vector
    store to answer.
  - Multiple topics can be learned and stored persistently. Neil can say
    "Jarvis, what do you know about X" to check if a topic exists.
  - Kill switch (STOP) pauses learning; it resumes on next run from last
    checkpoint. FORGET-ALL does NOT wipe the topic store — it only clears
    conversation memory.
  - The learned knowledge is stored in `memory/topics/` which is gitignored
    (can be large).
  - Research agent uses web search + optional PDF ingestion if Neil drops a
    file into a watched folder.
  - **Proactive briefings.** Jarvis is not purely reactive: it can deliver
    scheduled spoken summaries (e.g. a morning briefing) in addition to answering
    on request — a learned topic's progress, or (with Phase 7 connected) a daily
    cross-source digest. Schedules live in config; STOP/FORGET semantics above
    still apply. (Memory note: design Jarvis to volunteer timely summaries, not
    only respond when asked.)
- **Phase 7 — Desktop Co-Pilot Mode (optional).**

  A proactive layer that lets Jarvis manage Neil's entire desktop and digital
  life — files, email, calendar, Discord, Spotify, games, system tasks, AND
  business metrics where those APIs are connected — then report conversationally
  in Jarvis's voice. Business metrics are ONE optional capability among many, not
  the point. All sources are read-only by default; any action that sends, spends,
  refunds, publishes, or merges requires explicit Neil confirmation first (reuse
  the Phase 4 confirm-gate pattern). Every integration is optional: a missing key
  just removes that section from the briefing — it never breaks the rest.

  Capabilities (each optional, degrade independently):
  - **Files & system:** organize/find files, run routine desktop/system tasks
    (reusing Phase 4 file access + Phase 3 tools), all under the confirm-gate for
    anything destructive.
  - **Email & calendar:** read/summarize inbox, draft replies, read/create events
    (reuses the Phase 4 Gmail + Google Calendar integrations). Sending always
    needs confirmation.
  - **Comms & media:** Discord, Spotify, and other Phase 3 add-ons surfaced in the
    briefing and controllable by voice.
  - **Games:** Steam library/playtime, launch games (Phase 3 add-ons).
  - **App metrics (business):** downloads + revenue from app store / analytics APIs
    over a chosen window (e.g. last 7 days). Requires per-source keys (APPSTORE_*,
    GA_*), all optional.
  - **Ad performance (business):** spend, ROAS, per-creative performance from an ad
    platform (e.g. Meta Ads); identify best/worst creative. Requires
    META_ADS_TOKEN (optional).
  - **Organic content (business):** reach/views per post; surface best-performing
    hooks and suggest what to shift toward. Requires the relevant social API key
    (optional).
  - **Customer support (business):** read inbox, summarize tickets, draft replies.
    Auto-resolve only simple/templated cases; everything else queued for Neil's
    approval. Refunds ALWAYS require confirmation. Reuses Phase 4 Gmail.
  - **Dev-agent routing:** when a bug report arrives, hand it to the Claude Code
    dispatch pipeline (Phase 2) as a "developer agent" — it isolates the issue,
    drafts a fix, opens a PR, and reports the PR link back. Neil reviews before
    merge. NEVER auto-merges.
  - **Proactive daily briefing:** on a schedule (or on "Jarvis, how's everything"
    / "how's our app doing"), Jarvis delivers a spoken summary spanning EVERYTHING
    connected — desktop, comms, calendar, and business metrics — ending with a
    prioritized recommendation list.
  - **Recommendation engine:** suggest the day's top actions across all connected
    sources (e.g. "reply to the refund request, shift budget to the winning
    creative, you have a 3pm call").

  Hard rules for Phase 7:
  - Read-only by default. Send / spend / refund / publish / merge each need an
    explicit per-action confirmation.
  - The self-modification rule (#8) still applies — the dev-agent can never touch
    the Jarvis project folder.
  - All API keys optional; a missing key = that source shows "n/a" and the briefing
    skips it, never crashes.
- **Phase 8 — Additions & Multi-PC Connections (Neil's wishlist, 2026-06-11).**

  Rolling home for approved quality-of-life additions, plus the headline
  feature: **connect Jarvis to Neil's other PCs**.
  - Multi-PC: a lightweight Jarvis "node" agent on each other PC (same state-bus
    JSON contract over the network) so Neil can ask the main Jarvis to check
    vitals, browse files (read-only first), launch apps, or dispatch jobs on a
    remote machine ("on my laptop, open steam"). Auth via a shared secret in
    .env; rule #8 applies per-machine; every remote WRITE action confirm-gated.
  - Already landed under this banner: autonomous task board w/ sub-agents +
    budget watcher (on-screen executor: see **Computer Control Loop**);
    Computer Control Loop Layer-2 primitives (2026-06-12: local VLM eyes —
    screen_describe via qwen2.5vl — and vision-guided hands — screen_click/
    type/press/scroll in tools/screen_control.py, multi-monitor aware,
    danger-targets confirm-gated, live-verified clicking+typing into
    Notepad); ask-and-learn (unknown request -> Jarvis asks, remembers
    the answer as a routine); act-like-me browser control (tab close, etc.);
    live IP geolocation; Gmail/Calendar browser fallback.
  - Backlog: resolve the Gemini AQ. key properly; xAI Agent Tools API for live
    Grok grounding; HUD business view; phone notifications via ntfy.

- **Phase 9 — VM Sandbox & Host Isolation (final phase).**

  Move Jarvis's Python runtime into a Windows VM (Hyper-V or VMware) for full
  host isolation:

  - Ollama stays on the HOST machine (keeps GPU access). VM calls it over network
    bridge via host IP:11434. No GPU passthrough required.
  - Jarvis project files on host mounted into VM as a read-only network share.
    Jarvis reads and works on them but cannot write directly to host.
  - Write approval gate: proposed file changes stage in a VM-local temp folder.
    Neil reviews and approves before a one-way sync script pushes them to the
    real machine.
  - Emergency stop: shutting the VM instantly kills all Jarvis processes — host
    machine completely unaffected.
  - UI overlay (Phase 5) remains on the HOST so Neil always sees it regardless of
    VM state. VM pipes state JSON to host over network bridge.
  - VM snapshot taken automatically before each major agent job — full rollback
    available if something goes wrong.
  - This supersedes the ACL lock scripts from Phase 4 as the primary safety layer.
    ACL locks become secondary backup protection.
  - Migration path: Phase 8 is a lift-and-shift of the existing Python environment
    into the VM. No code changes to Jarvis itself — only the runtime location
    changes. Ollama endpoint switches from localhost to host bridge IP.

## Optional Integrations (planned add-ons)

All optional. Each is isolated behind a tool (like the existing tools layer) and
imported lazily, so a missing package or key never affects the always-on voice
stack — the tool just reports it's unavailable. Keys live in `.env` (rule #3).
Each integration attaches to the phase whose layer it belongs to.

### Phase 3 add-ons (tools layer)
- **Discord bot** (`discord.py`) — send messages, read notifications, join/leave
  voice channels by voice. Requires `DISCORD_BOT_TOKEN` from
  https://discord.com/developers.
- **Spotify control** (`spotipy`) — play / pause / skip / search by voice.
  Requires `SPOTIFY_CLIENT_ID` + `SPOTIFY_CLIENT_SECRET` from
  https://developer.spotify.com.
- **Steam Web API** — launch games, check playtime, search the library. Requires
  `STEAM_API_KEY` from https://steamcommunity.com/dev/apikey (free).
- **Minecraft RCON** — send server commands by voice. Requires
  `MINECRAFT_RCON_PASSWORD` + `MINECRAFT_RCON_PORT` (no external account).

### Phase 4 add-ons (file / system layer)
- **Google Calendar API** — read / create events by voice. Requires
  `GOOGLE_CALENDAR_CREDENTIALS` (OAuth client JSON from
  https://console.cloud.google.com) (free).
- **Gmail API** — read and send email by voice. Uses the SAME Google OAuth
  credentials as Calendar.
- **Notion API** — read / write notes and databases by voice. Requires
  `NOTION_TOKEN` from https://notion.so/my-integrations (free).

### Browser control — already covered (no extra key)
Chrome and Opera GX browser control is handled by **Playwright** (Phase 3) — no
separate API key or per-browser integration is needed. Playwright drives a
Chromium-based browser directly, which covers both.

## Conventions

- Modular: one concern per module; isolate each external service behind a function so it's
  swappable. Type hints. Small, reviewable commits with clear messages.
- `.gitignore`: `.venv/`, `__pycache__/`, `*.onnx`/model files, `.env`, `journal.md`, audio out.
- After each phase: a short note in `README.md` on how to run/test that phase.

## Repo structure (target)

```
jarvis/
  supervisor.py    launcher.py    killswitch.ahk    .env.example
  voice/   brain/   agents/   tools/   routines/   memory/
README.md   CLAUDE.md
```
