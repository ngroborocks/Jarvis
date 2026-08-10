# Project Jarvis — Build Specification

A local-first, voice-driven AI assistant that can run autonomous coding/agent jobs, drive
apps that have no API, learn routines, and be killed instantly. Built around your hardware,
your privacy requirements, and your two-tier "stop / forget" safety model.

---

## 1. Architecture: the two-brain hybrid

The core idea that makes "run it locally" and "use Claude to build things" both true:

- **Local brain (always-on).** Wake word, conversation, voice in/out, fast reasoning, and
  tool routing. Runs on your GPU(s). Private, instant, no per-token cost, and fully wipeable
  by your kill switch.
- **Cloud agent (on-demand).** When you say "Claude, build X," the local brain dispatches a
  job to **Claude Code / Claude Agent SDK** running *headless on your own machine*. It edits
  your real files locally and reports back when done. Heavy lifting, called in like a
  contractor — not always-on.

Everything flows through one **Supervisor** process that owns all the others. The Supervisor's
most important job is that it can kill everything instantly, and it never depends on the LLM to
do so.

```
                    ┌─────────────────────────────────────────┐
                    │           SUPERVISOR (privileged)         │
                    │   owns all children · holds kill paths    │
                    └─────────────────────────────────────────┘
                       │            │            │           │
              ┌────────┘     ┌──────┘      ┌─────┘     ┌─────┘
              ▼              ▼             ▼           ▼
        Voice loop     Local LLM      Tool router   Agent dispatch
     (wake/STT/TTS)   (the brain)   (browser/OBS/  (Claude Code,
                                      web/screen)    headless)
```

---

## 2. Hardware & the auto-adapting GPU logic

You want it to run on 1, 2, or 3 GPUs and reconfigure itself. This is a **launcher script**,
not a rewrite — it runs at startup, reads the hardware, and assigns roles.

**Detection → role assignment (run on every startup):**

1. Call `nvidia-smi` to count GPUs and read each card's VRAM.
2. Pick a config from a lookup table:

| GPUs present | LLM brain | Voice stack (STT+TTS) | Model size guidance |
|---|---|---|---|
| 1 × 4070 Ti (12GB) | 4070 Ti (shared) | same card | 8B class, leave headroom |
| + 3060 (12GB) | 4070 Ti (dedicated) | **3060** (offloaded here) | 8–14B brain |
| + 3rd card / 5090 | biggest card | smallest card | up to 70B quantized on a 5090 |

3. Launch the inference server with the chosen device map.

**Why segregate instead of pool:** combining a 4070 Ti + 3060 with `llama.cpp --tensor-split`
pools VRAM but the slower Ampere 3060 bottlenecks token generation (and there's no NVLink).
Putting the voice models on the 3060 and keeping the 4070 Ti purely for the LLM avoids that
entirely. If you don't specify a split, llama.cpp auto-distributes by memory — so the "adapt"
behavior is mostly free.

**Upgrade path:** the RTX 5090 (32GB) is the 2026 sweet spot and runs up to a 70B model
quantized on one card. If/when you get it: 5090 = brain, 4070 Ti = voice/aux, and you can skip
the 3060 (little gain next to a 5090, plus heat/power). Budget alternative: a used RTX 3090
(24GB).

**Latency reality check:** a 12GB-class card runs the full wake → Whisper → 8B LLM → TTS loop
at roughly 1–2 seconds end-to-end — comparable to Alexa/Google.

---

## 3. The voice loop

Pipeline: **wake word → speech-to-text → LLM → text-to-speech**, streamed so it starts talking
before it finishes thinking.

- **Wake word ("hot ears"):** openWakeWord (MIT, free, custom words; "Hey Jarvis" is a prebuilt
  model) or Picovoice Porcupine. Optionally add a **push-to-talk hotkey** for when you don't
  want to say the wake word.
- **Ears (STT):** faster-whisper / whisper.cpp, local.
- **Mouth (TTS):** start with **Kokoro-82M** (top-rated small local model, 50+ voices, runs on
  almost anything). Swap to **XTTS-v2 / Chatterbox** later if you want a *cloned* characterful
  voice (proper British-butler Jarvis), or Orpheus for max expressiveness.
- **Interruption (barge-in):** you should be able to talk over Jarvis and have it stop. Use
  voice-activity detection + turn-taking so it yields mid-sentence but doesn't cut out on a
  brief pause.
- **Don't let it hear itself:** mute the mic (or use echo cancellation) while TTS is playing,
  or the wake word will trigger on its own voice. Easy to forget, annoying to debug.

---

## 4. The brain(s)

Match the model to the role rather than picking one do-everything model:

- **Conversational layer:** a fast 8–14B instruct model for snappy replies.
- **On-demand reasoning:** load a heavier model (an R1-distilled 32B is the popular single-GPU
  reasoning pick) only when a hard question needs it.
- **Heavy coding/agent jobs:** Claude (cloud) via Section 5 — unless you choose fully-local.

Exact model names churn monthly; check a current leaderboard when you set up. The Llama, Qwen,
and DeepSeek-R1-distill families are the ones to look at.

**Persona:** give the local brain a fixed system prompt so "Jarvis" has a consistent character,
knows your name, your machines, and your routines.

---

## 5. Tools & automation

- **"Claude, make this — notify me when done":** Claude Code's exact use case. Run it headless
  (the `-p` flag), and use a **Stop / Notification hook** that fires when the job finishes so
  Jarvis can announce *"Done with the app."* Hooks also enforce policy (auto-lint, block
  dangerous commands).
- **Macro fallback (no API):** Playwright for browser automation; GUI/computer-use automation
  for desktop apps with no clean interface. Reserve cursor-level control for things that
  genuinely have no API.
- **Web search — only when asked:** keep the search tool *out* of the default toolset. Expose it
  only on an explicit trigger ("Jarvis, search the web for…") or a "research mode" you toggle.
  It physically can't search unless invoked.
- **Screen access + "second cursor":**
  - Screen *capture* (so it can "look") is easy and standard.
  - A true independent cursor: **Windows has only one system cursor**, so the clean options are
    (a) **background/window-targeted input injection** — clicks a specific window by its handle
    *without moving your physical mouse*, or (b) run the agent's GUI work in a **separate
    virtual display / VM** it fully controls, mirrored into a window you watch. On **Linux**,
    Multi-Pointer X (MPX) gives a real second pointer.
  - Recommendation: start with background input injection (no fighting your mouse); go to a
    VM/virtual display only if you want to *watch* it work in isolation.

---

## 6. The "Jarvis, livestream Valorant" routine

A chained macro. Most of it has clean, safe hooks:

1. **Launch Valorant** — start the Riot Client with its Valorant launch argument.
2. **OBS** — drive it via **obs-websocket** (start/stop stream, switch scenes) programmatically.
   No screen-poking needed.
3. **Twitch chat** — open `twitch.tv/popout/<channel>/chat` in a browser window.
4. **The learned add-on** ("next time you open Valorant, also open Twitch chat") — store as a
   named routine rule: `on launch_valorant → also open_twitch_chat`. Teaching a new step appends
   to the routine. This is where "Jarvis learns my habits" lives (see Memory, Section 7).

> **⚠️ Anti-cheat caution:** Valorant's Vanguard is kernel-level and hostile to input
> injection/overlays *inside the game*. Launching the game, driving OBS, and opening browsers
> are all outside the game and fine. **Never have the agent send mouse/keys into Valorant
> itself** — that risks a ban. Keep Jarvis's hands on the launcher/OBS/browser, never on
> gameplay.

---

## 7. Memory model (three tiers)

Splitting memory is what makes your "forget" switch safe and your "reload the journal" idea work.

- **Working memory** — the live conversation and what it's currently doing. Held in RAM.
  *This is what FORGET-ALL wipes.* Continuously appended to a **journal file** (`journal.md` or
  JSONL) as it runs.
- **Routines / skills** — taught automations like the Valorant chain. Stored in a **separate
  persistent config**. FORGET-ALL must *not* erase these, or one accidental wipe nukes all your
  setup.
- **Long-term knowledge (optional)** — facts about you, preferences, project notes, in a vector
  store for recall. Persistent, but separately purgeable if you ever want a true clean slate.

**Recovery (your accident-proofing):** if you fire FORGET-ALL by mistake, say *"Jarvis, reload
from your journal"* — it reads the journal file back into working memory and you're restored.

---

## 8. Kill switches (your #1 priority)

**Cardinal rule:** the kill paths run through the **Supervisor**, never through the LLM. If the
AI is in the loop it can hang or stall the shutdown. The Supervisor is dumb, privileged, and
always responsive.

**Switch 1 — STOP ("halt right now").** Interrupts the current task, cuts TTS mid-sentence,
halts running automation. **Keeps all memory.** Single easy hotkey — e.g. `Ctrl+Alt+Space` —
because you'll use it constantly and casually.

**Switch 2 — FORGET-ALL ("wipe live memory").** Clears working memory (RAM + context). Keeps
routines and long-term knowledge. Make it **deliberate** so you can't fire it by accident — a
**press-and-hold** combo, e.g. hold `Ctrl+Alt+Shift+K` for ~2 seconds. Wipes working memory but
the journal file survives for reload.

**(Optional) Switch 3 — PURGE ("as if it never existed").** Even more guarded. Kills everything,
deletes the journal, clears long-term memory, cuts network so any cloud agent stops. For the
rare true no-trace reset.

**Routing — how to wire the hotkeys:**
- On **Windows**, a small **AutoHotkey** script is the most robust option: it registers the
  global hotkeys at the OS level and signals the Supervisor (independent of your Python process,
  so it works even if the app is busy/hung). A Python `keyboard`/`pynput` listener works too but
  is less bulletproof.
- A **physical USB panic button** mapped to STOP is a nice optional redundancy.
- **Sandbox agents in Docker** so a kill = destroy the container, leaving zero residue.

---

## 9. Additional ideas worth building in

- **Phone notifications.** Pipe "done with the job" to your phone (ntfy.sh or Pushover) so
  notify-me-when-done reaches you away from the desk.
- **Confirmation gates.** Before destructive actions (delete, overwrite) or anything that spends
  money (Claude API calls), have Jarvis confirm. The Agent SDK supports a budget cap so a
  runaway job can't rack up cost.
- **Audit log / "what did you just do?"** A human-readable trail of actions taken. Good for trust
  and for debugging routines.
- **Dry-run mode for new automations.** When you teach a new routine, have it describe the steps
  and run once with you watching before it's allowed to act unattended.
- **Vision / screen understanding.** A local vision model (or screenshot → Claude) so "look at
  my screen and tell me what's wrong" works.
- **Status/telemetry.** "Jarvis, status" → GPU temp, VRAM in use, what models/agents are running.
- **Cross-machine dispatch.** Claude Code's remote/headless control can run jobs on another box,
  so a heavy build doesn't tie up your gaming rig.
- **Routine editor.** A simple way to list/inspect/edit taught routines (since FORGET-ALL won't
  clear them, you'll want visibility).

---

## 10. Recommended tech stack

| Layer | Pick | Notes |
|---|---|---|
| Language | Python 3.11+ | Matches your existing setup |
| Voice pipeline | **RealtimeSTT** (+ a TTS lib) or **Pipecat** | RealtimeSTT = lighter/local-first w/ VAD + wake word; Pipecat = fuller turn-taking/interruption, supports local + Anthropic |
| Wake word | openWakeWord / Porcupine | "Hey Jarvis" prebuilt |
| STT | faster-whisper / whisper.cpp | Local |
| TTS | Kokoro-82M → XTTS-v2/Chatterbox later | Fast/clean → cloned voice |
| LLM serving | llama.cpp server (multi-GPU control) | Ollama is easier for single-GPU but weaker at multi-GPU splits |
| Heavy agent | Claude Agent SDK / Claude Code (headless) | Python SDK; hooks for notify-on-done |
| Browser macro | Playwright (Python) | You've used this before |
| OBS control | obs-websocket (obsws-python) | Clean, no screen-poking |
| Hotkeys/kill | AutoHotkey (Windows) → Supervisor | OS-level, independent of the app |
| Sandbox | Docker | "Nuke the container" = no residue |
| Notifications | ntfy.sh / Pushover | To your phone |

---

## 11. Build order (and how to actually start)

Build the foundation and the *brakes* before you give it any real power.

**Phase 0 — Talk to it (a weekend).**
Set up a fresh Python env. `pip install` the voice libs. Get the loop working:
wake word → Whisper → local 8B model → Kokoro, talking back. Goal: say "Hey Jarvis, what time is
it?" and hear an answer. Wrap it in the auto-detect GPU launcher from Section 2.

**Phase 1 — The brakes.** Build the Supervisor + STOP hotkey + FORGET-ALL hold-combo + the
journal file and "reload from journal." Do this *before* giving it tools.

**Phase 2 — Claude dispatch.** Wire the local brain to fire a headless Claude Code job and a
notify-on-done hook (desktop + phone). "Jarvis, build me a script that…" → it works → it pings
you.

**Phase 3 — Tools & routines.** Add Playwright + OBS control + gated web search. Build the
routine system and the Valorant launch chain.

**Phase 4 — Screen & macro.** Background input injection (or VM) for no-API apps. Optional
vision/screen understanding.

**Phase 5 — Flair.** HUD/translucent overlay, avatar + streaming, voice cloning.

Suggested repo shape:

```
jarvis/
  supervisor.py        # owns processes, holds kill paths
  launcher.py          # detects GPUs, assigns roles, starts inference
  voice/               # wake word, STT, TTS, interruption
  brain/               # local LLM client + persona/system prompt
  agents/              # Claude Code dispatch + hooks
  tools/               # playwright, obs, web_search (gated), screen
  routines/            # routine engine + taught-routine configs
  memory/              # journal + long-term store
  killswitch.ahk       # AutoHotkey global hotkeys (Windows)
```

---

## 12. Your decisions so far

- **Hardware:** 4070 Ti now; flexible to add a 3060 later (and a 3rd card). Launcher auto-adapts.
- **Streaming:** the "livestream Valorant" app-launch chain (Section 6).
- **Kill switches:** two — STOP (keeps memory) + FORGET-ALL (wipes working memory, journal
  survives for reload).
- **Still open:** local-only vs Claude for heavy agent jobs (recommended: hybrid); exact local
  model; whether you want the optional PURGE switch and phone notifications.
