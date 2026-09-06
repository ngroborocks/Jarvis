# CLAUDE.md — Jarvis standing context for coding agents

Read fully before any work. Durable context only — branch state, open bugs, and
in-flight work live in HANDOFF.md / BACKLOG.md, never here.

## Project overview
Jarvis is a local-first, voice-driven desktop AI assistant for Windows: an
always-on co-pilot that hears natural-language commands, reasons over them with a
local LLM, and executes real actions through a registered tool/skill layer — no
pre-programmed macros. A cloud "smart lane" (Anthropic API) handles hard turns
and doubles as the teacher for a distillation loop: honesty-verified, graded
real-usage traces → per-skill QLoRA on the local brain, so the system needs the
cloud less over time. Target shape is two layers: a frontier-class planner on
top, distilled small local specialists doing the work. Truthfulness is
architectural — an honesty chokepoint blocks any success/state claim the real
tool results don't support.

## Stack
- Windows desktop, Python, `.venv`, PowerShell. Repo: private GitHub `ngroborocks/Jarvis`.
- Local inference: Ollama — brain `qwen3:30b-a3b` (RTX 5090, digest `ad815644918f`),
  vision `qwen2.5vl:7b` (RTX 4070 Ti, digest `5ced39dfa4ba`). Digests of record: CHECKPOINT.md.
- Cloud smart lane / teacher: Anthropic API. (A legacy Gemini smart-lane path may
  linger in code [VERIFY-IN-REPO] — Anthropic is canonical.)
- Voice: faster-whisper (STT) + Kokoro (TTS), both pinned to the 4070 Ti — PyTorch
  lacks sm_120/Blackwell support, so nothing Torch-based runs on the 5090.
- Playwright (browser) · OBS websocket (streaming) · DuckDuckGo (keyless search) · ntfy (push).
- Memory, three tiers: RAM working memory (~20-turn budget; oldest turns summarized
  by qwen3 into `vault/raw/` and dropped) → `journal.md` (append-only crash recovery)
  → Obsidian-style `vault/` (permanent knowledge; currently gitignored).
- Traces: every turn, all lanes, appends one JSONL record to
  `vault/traces/smartlane.jsonl` via `dispatch/trace.py` — the future training set.

## Architecture invariants
- Routing: fast lane (local qwen3) first; smart-lane escalation only on explicit
  search/escalation triggers — never silent.
- Brain calls default `/no_think`; thinking is an explicit per-request escalation
  for planner/complex turns [VERIFY-IN-REPO: baseline may still be thinking-on].
- Honesty chokepoint is non-negotiable: `outcome` derives from real tool results,
  never from reply wording. A truthful failure beats a fabricated success — fake
  successes also poison the training traces.
- New capabilities ship flag-gated, default OFF (`JARVIS_PLANNER`, `JARVIS_COUNCIL`
  pattern), until validated live.
- Skills in medical/legal/finance/health/security domains are info-only. No advice,
  no actions.
- Tool registry must never load empty — startup asserts and aborts loudly.

## Boss/coder routing rules
Work runs boss → coder. The boss (Neil, or a planner session he runs) issues task
packets (TASK / CONTEXT / DONE-WHEN / FORBIDDEN). Coders:
1. Execute exactly one packet, on a named branch, nothing beyond its scope.
2. Commit per discrete unit; small reviewable commits. No force-push, no history
   rewrite, no deleting branches.
3. PROTECTED PATHS — `killswitch.py`, `supervisor.py`, `brain/`, `llm.py`: hard
   stop. Touch only if the packet names the file explicitly; otherwise hand back
   a patch in your report and stop. Merge conflicts in protected files: abort
   that merge, leave it for the human, continue with the rest.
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
- GPU split is deliberate: 5090 = inference + future QLoRA; 4070 Ti = voice + vision.
- Training-data discipline: only honesty-verified, council/human-graded real traces
  enter fine-tuning sets. No third-party agent traces, no synthetic filler.

## Commands  [VERIFY-IN-REPO — resolve this whole section in backlog P01]
- Working dir: `C:\Users\NEILG\Desktop\Jarvis`, activate `.venv` first.
- Run assistant: `python jarvis_phase0.py` (watch the `[tools] registered` line —
  expect the full count, 80 registered / 47 callable).
- Tests: `pytest -q` (house prompts have also used `python -m tests.*`).
- Models present: `ollama list` — digests must match CHECKPOINT.md.
- Feature flags via env: `JARVIS_PLANNER`, `JARVIS_COUNCIL` (default off).
