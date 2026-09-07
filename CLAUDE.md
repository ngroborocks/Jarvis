# CLAUDE.md — Project Jarvis

Persistent build instructions and standing context for Claude Code and any other
coding agent. Read this fully at the start of every session. Durable context only:
branch state, open bugs, and in-flight work live in `HANDOFF.md` / `BACKLOG.md`,
never here.

This is a **phased** build: do only the phase (or task packet) I name, then stop
for me to test on hardware.

---

## Project overview

Jarvis is a local-first, voice-driven desktop AI assistant for Windows: an
always-on co-pilot that hears natural-language commands, reasons over them with a
local LLM, and executes real actions through a registered tool/skill layer — no
pre-programmed macros. The always-on local brain handles wake word, conversation,
and voice; heavy coding/agent jobs are dispatched to Claude Code headless. It can
drive apps that have no API, learn routines, and be killed instantly.

A cloud "smart lane" (Anthropic API) handles hard turns and doubles as the teacher
for a distillation loop: honesty-verified, graded real-usage traces → per-skill
QLoRA on the local brain, so the system needs the cloud less over time. Target
shape is two layers: a frontier-class planner on top, distilled small local
specialists doing the work. Truthfulness is architectural — an honesty chokepoint
blocks any success/state claim the real tool results don't support.

The assistant is built for Mick; the boss issuing work packets is Neil.
<!-- CONFLICT: the original build brief names the end user "Mick" throughout
(persona edits, hardware tests) while the standing-context doc names "Neil" as
the boss/operator. Both names kept; confirm whether these are the same person
(nickname) or two people, and normalise. -->

## Stack

- Windows desktop, Python 3.11+, `.venv`, PowerShell. Repo: private GitHub
  `ngroborocks/Jarvis`.
- Local inference: Ollama — brain `qwen3:30b-a3b` (RTX 5090, digest
  `ad815644918f`), vision `qwen2.5vl:7b` (RTX 4070 Ti, digest `5ced39dfa4ba`).
  Digests of record: `CHECKPOINT.md`.
- Cloud smart lane / teacher: Anthropic API. (A legacy Gemini smart-lane path may
  linger in code [VERIFY-IN-REPO] — Anthropic is canonical.)
- Voice: faster-whisper (STT) + Kokoro (TTS), both pinned to the 4070 Ti —
  PyTorch lacks sm_120/Blackwell support, so nothing Torch-based runs on the 5090.
- Playwright (browser) · OBS websocket (streaming) · DuckDuckGo (keyless search)
  · ntfy (push).
- Memory, three tiers: RAM working memory (~20-turn budget; oldest turns
  summarized by qwen3 into `vault/raw/` and dropped) → `journal.md` (append-only
  crash recovery) → Obsidian-style `vault/` (permanent knowledge; currently
  gitignored). Working memory is wiped by FORGET; routines/skills persist across
  FORGET; the vault is the optional long-term store.
- Traces: every turn, all lanes, appends one JSONL record to
  `vault/traces/smartlane.jsonl` via `dispatch/trace.py` — the future training set.
- Kill switches via AutoHotkey v2.

## Decisions (already made — don't re-litigate, but tell me if one looks wrong)

- **Heavy agent jobs:** HYBRID. Local model is the always-on brain; dispatch big
  coding tasks to Claude Code / Claude Agent SDK headless.
- **Local model:** start with `llama3.1:8b` via Ollama. (Easy to swap later.)
  <!-- CONFLICT: this Phase-0 decision says llama3.1:8b; the Stack section above,
  CHECKPOINT.md, and the live .env run qwen3:30b-a3b; dispatch/model_config.py
  defaults to qwen3:14b and brain/llm.py still defaults to llama3.1:8b (V6_PLAN
  lists that split default as a Phase-0 debt). Kept verbatim as the historical
  decision; the operative brain today is qwen3:30b-a3b. -->
- **Persona:** concise, dry, helpful — "Jarvis." No markdown/lists/emojis in
  spoken replies. (Mick will edit the persona string.)
- **OS:** Windows (kill switches via AutoHotkey v2).
- **Language:** Python 3.11+.
- **GPU split is deliberate:** 5090 = inference + future QLoRA; 4070 Ti = voice +
  vision.

## Architecture

Everything runs under one **Supervisor** process that owns all children and holds
the kill paths. Children: voice loop (wake/STT/TTS), local LLM client, tool
router, agent dispatch.

### Architecture invariants

- Routing: fast lane (local qwen3) first; smart-lane escalation only on explicit
  search/escalation triggers — never silent.
- Brain calls default `/no_think`; thinking is an explicit per-request escalation
  for planner/complex turns [VERIFY-IN-REPO: baseline may still be thinking-on].
- Honesty chokepoint is non-negotiable: `outcome` derives from real tool results,
  never from reply wording. A truthful failure beats a fabricated success — fake
  successes also poison the training traces.
- New capabilities ship flag-gated, default OFF (`JARVIS_PLANNER`,
  `JARVIS_COUNCIL` pattern), until validated live.
- Skills in medical/legal/finance/health/security domains are info-only. No
  advice, no actions.
- Tool registry must never load empty — startup asserts and aborts loudly.

## HARD RULES (do not violate)

1. **Kill switches never route through the LLM.** The Supervisor handles them
   directly so they work even if the model is busy or hung.
2. **Never send mouse/keyboard input *into* Valorant** (Vanguard anti-cheat). You
   may launch the game and drive OBS/browser only.
3. **Never commit secrets.** API keys live in `.env` (gitignored). Read them at
   runtime.
4. **Don't trust your memory for fast-moving voice libraries** (RealtimeSTT,
   Kokoro). Verify calls against current docs, or isolate them behind a function
   and flag them for Mick to test.
5. **Mute the mic while TTS is playing** (or the wake word triggers on Jarvis's
   own voice).
6. **Web search is gated:** never in the default toolset; only on an explicit
   trigger.
7. Plan before coding; commit when a phase works; **stop after each phase**.
8. **PROTECTED PATHS — `killswitch.py`, `supervisor.py`, `brain/`, `llm.py`:
   hard stop.** Touch only if the packet names the file explicitly; otherwise
   hand back a patch in your report and stop. Merge conflicts in protected files:
   abort that merge, leave it for the human, continue with the rest.

## Boss/coder routing rules

Work runs boss → coder. The boss (Neil, or a planner session he runs) issues task
packets (TASK / CONTEXT / DONE-WHEN / FORBIDDEN). Coders:

1. Execute exactly one packet, on a named branch, nothing beyond its scope.
2. Commit per discrete unit; small reviewable commits. No force-push, no history
   rewrite, no deleting branches.
3. Respect the PROTECTED PATHS rule above (HARD RULE 8).
4. Every DONE-WHEN condition needs a passing test that proves it — "it claims it
   works" and "a test proves it" are different things.
5. Finish-and-stop: complete the packet, emit one consolidated pass/fail report
   (what ran, what passed, what's unverified, protected files untouched), halt.
   No opportunistic fixes, no follow-on work, no mid-run questions. Overnight
   (dispatch-and-sleep) runs must be safe to leave unattended.
6. Change one thing, verify, move on. Never widen scope to model or framework
   swaps — every live failure to date has been wiring/truthfulness, not model IQ.

## Key constraints

- IP: "Jarvis" is Marvel/Disney — rename is mandatory before ANY commercial step,
  alongside attorney review of the IP audit (independent implementation confirmed
  vs. the inspiring tutorial) and of OpenAI/Anthropic ToS on training from model
  outputs. None of this blocks private development.
- Training-data discipline: only honesty-verified, council/human-graded real
  traces enter fine-tuning sets. No third-party agent traces, no synthetic filler.

## Components

- **GPU launcher:** detect GPUs via `nvidia-smi`; assign roles (1 card = shared;
  2+ = biggest card runs LLM, smallest runs voice stack). Auto-adapts when cards
  are added.
- **Voice:** wake word (openWakeWord / "Hey Jarvis") → faster-whisper STT → LLM →
  Kokoro TTS, streamed, with barge-in interruption.
- **Brain:** Ollama client, persona system prompt, working memory in RAM.
- **Memory (three tiers):** working (RAM, wiped by FORGET, appended to
  `journal.md`) · routines/skills (persistent config, NOT wiped by FORGET) ·
  optional long-term vector store.
- **Agent dispatch:** fire headless Claude Code jobs; notify-on-done hook (desktop
  + optional phone via ntfy/Pushover); budget cap so runaway jobs can't rack up
  cost.
- **Tools:** Playwright (browser), obs-websocket (OBS), gated web search, screen
  capture, background/window-targeted input injection for no-API apps.
- **Routines:** named rules like `on launch_valorant → also open_twitch_chat`;
  teaching a step appends to the routine; persists across FORGET.
- **Kill switches:** STOP (`Ctrl+Alt+Space`, interrupt + cut speech, keep memory)
  · FORGET-ALL (hold `Ctrl+Alt+Shift+K` 2s, wipe working memory, keep
  journal+routines) · optional PURGE (guarded, deletes journal + long-term + cuts
  network).

## Build phases — do ONE per session, then stop

- **Phase 0 — Talk loop + GPU launcher.** Foundation: wake → STT → LLM → TTS,
  plus auto-detect launcher. Use the provided `jarvis_phase0.py` as the starting
  point. Set up repo + `.gitignore`.
- **Phase 1 — The brakes.** Supervisor + both kill switches + `killswitch.ahk` +
  journal + "reload from journal." Build before giving it any real power.
- **Phase 2 — Claude dispatch.** Headless coding-job dispatch + notify-on-done +
  budget cap. API key from `.env`.
- **Phase 3 — Tools & routines.** Playwright + OBS + gated web search + routine
  engine + the "livestream Valorant" chain.
- **Phase 4 — Screen & macro.** Screen capture + input injection (or VM) for
  no-API apps. Optional vision/screen understanding.
- **Phase 5 — Flair.** HUD/translucent overlay, avatar + streaming, voice cloning.

## Conventions

- Modular: one concern per module; isolate each external service behind a
  function so it's swappable. Type hints. Small, reviewable commits with clear
  messages.
- `.gitignore`: `.venv/`, `__pycache__/`, `*.onnx`/model files, `.env`,
  `journal.md`, audio out.
- After each phase: a short note in `README.md` on how to run/test that phase.

## Repo structure (target)

```
jarvis/
  supervisor.py    launcher.py    killswitch.ahk    .env.example
  voice/   brain/   agents/   tools/   routines/   memory/
README.md   CLAUDE.md
```

## Commands  [VERIFY-IN-REPO — resolve this whole section in backlog P01]

- Working dir: `C:\Users\NEILG\Desktop\Jarvis`, activate `.venv` first.
- Run assistant: `python jarvis_phase0.py` (watch the `[tools] registered` line —
  expect the full count, 80 registered / 47 callable).
- Tests: `pytest -q` (house prompts have also used `python -m tests.*`).
- Models present: `ollama list` — digests must match CHECKPOINT.md.
- Feature flags via env: `JARVIS_PLANNER`, `JARVIS_COUNCIL` (default off).

## Brain training — architecture decision pending (2026-07-15)

**The experiment to settle (data GATHERED, queue NOT yet built, decision
deferred to eval):** ONE 30B generalist brain (current: qwen3:30b-a3b,
swappable) **vs** THREE domain-split 8B specialists + a manager/router.
Specialists split by **DOMAIN** per `training/data/domain_map.json`:
A = system/apps/desktop control · B = files/notes/data · C = info/web/meta/comms.
Each specialist carries its own FULL behavior mix.

**Hard invariant:** trace CATEGORIES — action / clarify / honest_failure —
are *behaviors* (act / ask / admit). They are tagged on every trace but must
**NEVER become a training split**; every trained model, generalist or
specialist, trains on all three. Splitting by category would produce a model
that only acts (v2's over-acting bug, institutionalized).

**Dataset status:** the v4-big banked set (`training/data/train_v4_big.jsonl`
+ per-domain slices `train_v4_domainA/B/C.jsonl`, manifest with sha256s,
backup in `Desktop\jarvis_dataset_bank\`) carries BOTH tags on every trace,
so either architecture can be trained from the same bank. The training queue
(30B generalist vs 3×8B specialists) is a SEPARATE future dispatch; it needs:
base model choices (30B MoE vs qwen3:8b), the per-job data files above, and
the proven QLoRA recipe (`training/configs/brain_30b_v*.yaml`, RunPod merge
per `training/MERGE_V3_RUNBOOK.md`).

**Runtime council (condensed local option):** default runtime = Planner +
Verifier/Safety (+ Executor when acting) as the always-on lanes; the full
6-role council is reserved for OFFLINE grading/eval passes, not the live
voice loop (latency + VRAM).

**Micro-tier candidate (2026-09-07, experimental, OFF):** `qwen3:1.7b`
(Ollama digest `8f68893c685c`, 1.4 GB Q4_K_M, tools + thinking) is registered
in `dispatch/model_config.py` as `MICRO_TIER` behind `JARVIS_MICRO_TIER=0`. It
is a bake-off candidate only (see `training/eval/run_eval.py`); it is not wired
into live routing.
