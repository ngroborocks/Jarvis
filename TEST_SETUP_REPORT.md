# Test Setup Report — floating files committed, repo readied for live baseline

**Outcome:** repo is on `integration/converge` with the 4 floating files resolved; runtime
preflight passed; live-test checklist delivered (`LIVE_TEST_CHECKLIST.md`). **Brain is STOCK
`qwen3:30b-a3b` — this is the pre-fine-tune BASELINE. `main` was NOT promoted; the brain was
NOT changed.**

## Phase 1 — floating files: what landed where
Committed to **`integration/converge`** (the branch under test) and pushed (`672a585..838d60a`):

| File | Commit | Disposition |
|------|--------|-------------|
| `jarvis_phase0.py` | `a3cb86b` tune(voice) | STT end-of-speech tuning (`post_speech_silence_duration 0.2→0.8`, `silero_sensitivity 0.4`). No dedicated owning branch → committed to `integration/converge` per the ambiguity rule. **See caveat below** — this file is the *standalone* talk-loop, not the supervisor path. |
| `Jarvis/tools/config.py` | `838d60a` feat(config) | OpenRouter runtime defs (`OPENROUTER_API_KEY` / `OPENROUTER_MODEL`). |
| `Jarvis/.env.example` | `838d60a` feat(config) | OpenRouter **template** block. **Secret-scanned: key value is empty** — safe. Reconstructed on integration's version so the merge's `JARVIS_PLANNER`/`JARVIS_COUNCIL` doc blocks were preserved (my floating copy predated them and would have deleted them). |

**Left uncommitted (with reason):**
- `training/logs/export_stats.json` — my working-tree copy was a transient re-run's numbers.
  `integration/converge` already has a committed version (from the 30B-export merge), so the
  transient float was dropped and the committed version stands. No source value lost (git
  history holds every version).
- Untracked project docs (`AUDIT_REPORT.md`, `BACKLOG.md`, `DECISIONS.md`, `HANDOFF.md`,
  `CLAUDE (2).md`, `.claude/`) and `Jarvis/vault/…` (gitignored user data) — left as-is; not
  part of this mission, and vault data is never committed.

## Phase 2 — repo on the test branch
- **Branch:** `integration/converge` @ `838d60a` — **49 ahead / 0 behind** `origin/main`, clean tree.
- **`main` untouched:** still `4e5dac1` (`baseline-working-v1`) — the known-good fallback.
- **Promotion of `main` is deferred** until after a clean live session. NOT done here.

## Phase 3 — runtime preflight (read-only; nothing changed)
| Check | Result |
|-------|--------|
| **Brain (served)** | `Jarvis/.env` → `OLLAMA_MODEL=qwen3:30b-a3b` = **STOCK**. Both `qwen3:30b-a3b` (id `ad815644918f`) and `jarvis-brain-v2` exist in Ollama; nothing loaded yet (Ollama loads on first request). Brain **not changed**. |
| **Smart lane** | ON — `CLAUDE_MODEL=claude-opus-4-8`; no `FORCE_LOCAL` in `.env`. Voice loop falls through to `brain/agent.py::respond` (`voice/loop.py:1177`), which carries the Rule #6 search gate + clarify + honesty chokepoint. |
| **Voice stack** | **Available in the project venv `Jarvis\.venv`** — `faster-whisper`, `RealtimeSTT`, `kokoro`, `torch` all import cleanly. (System Python lacks them — you MUST launch from the venv.) STT on the supervisor path: `voice/stt.py`, `JARVIS_STT_SILENCE` default **1.0s**, wake sensitivity 0.35, model `large-v3-turbo`. |
| **Planner** | **OFF** — `JARVIS_PLANNER` defaults to `"0"` and is not set in `.env`. |
| **Council** | **OFF** — `JARVIS_COUNCIL` defaults to `"0"` and is not set in `.env`. |
| **STOP kill switch** | **F9** (per `killswitch.ahk`) — cuts speech + current action, keeps memory. (Note: the doc mentions Ctrl+Alt+Space, but the wired hotkey is **F9**.) |

### ⚠️ Caveat on the `jarvis_phase0.py` STT change
The two entrypoints have **separate** STT configs. `supervisor.py` builds its recorder from
`voice/stt.py` (already tuned: 1.0s silence via `JARVIS_STT_SILENCE`) and does **not** import
`jarvis_phase0.py`. So the committed `jarvis_phase0.py` tuning only affects the *standalone*
`python jarvis_phase0.py` talk-loop — it does **not** change the supervisor session you'll run
for this checklist. No action needed (supervisor's STT is already gentle); flagging so you're not
surprised the 0.8/0.4 values don't appear on the supervisor path. If you want them there, that's a
one-line `voice/stt.py` default change for later — I did not make it (out of scope, and it's a
non-protected file I'd rather you own).

## Launch command (full runtime, smart lane, NOT planner)
```
cd C:\Users\NEILG\Desktop\Jarvis\Jarvis
.\.venv\Scripts\python.exe supervisor.py
```
Then, in a second window, start the hotkeys:
```
AutoHotkey.exe C:\Users\NEILG\Desktop\Jarvis\Jarvis\killswitch.ahk
```
(First voice request will load `qwen3:30b-a3b` into VRAM — expect a few seconds on turn 1.)

## The deliverable
➡️ **`LIVE_TEST_CHECKLIST.md`** — 10 spoken utterances in 4 graded groups (search-gate, clarify,
tool-honesty, end-to-end) + a safety note. Each has the exact utterance, expected honest
behavior, what failure looks like, and a PASS/FAIL box.

## Bottom line
- Brain is **STOCK `qwen3:30b-a3b`** — this run is the **BASELINE** before any fine-tune adoption.
- `jarvis-brain-v2` is present but **not** loaded; the adapter is backed up (same-disk only —
  still recommend an off-disk copy).
- **Do not promote `main`** until a clean-enough live session says the merged branch is good.
  `main` stays at `baseline-working-v1` as the fallback.
