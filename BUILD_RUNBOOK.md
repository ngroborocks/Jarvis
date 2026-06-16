# Jarvis — Build Runbook

How to drive Claude Code (VS Code) to build this. Keep this open while you work.

---

## Should you use GitHub? — Yes.

When an agent edits many files across a project, version control is what saves you when a
change breaks something. Reasons:

- **Revert button.** If Claude Code makes a mess, `git checkout` undoes it instantly.
- **Reviewable diffs.** You see exactly what changed each phase before trusting it.
- **Backup + history.** Your whole Jarvis, safe and timestamped.

**Setup (do once, by hand):**
1. Make a **private** repo on GitHub (e.g. `jarvis`).
2. In your project folder: `git init`, then connect the remote GitHub gives you.
3. Put `CLAUDE.md` and the two starter files in the folder.
4. Let Claude Code create the `.gitignore` in Phase 0 (it'll exclude `.venv`, models, `.env`).
5. **Commit after each working phase** — tell Claude Code to do it, or do it yourself.

> ⚠️ Never commit your `.env` (API keys). The `.gitignore` handles this — just don't override it.

---

## Part A — What YOU do by hand (Claude Code can't)

**One-time setup (before Phase 0):**
- [ ] Install NVIDIA drivers + CUDA toolkit for your 4070 Ti.
- [ ] Install Python 3.11+ and create a venv (`python -m venv .venv`).
- [ ] Install **Ollama** (ollama.com), then `ollama pull llama3.1:8b`.
- [ ] Install **Node.js LTS** + the **Claude Code extension** in VS Code, and sign in.
- [ ] Install **AutoHotkey v2** (for the kill switches).
- [ ] Set your default mic + speakers in Windows sound settings.
- [ ] Create the private GitHub repo (above) and drop in `CLAUDE.md` + starter files.

**Before Phase 2:**
- [ ] Get an Anthropic API key (or confirm your Claude plan covers headless use), put it in `.env`.

**Before Phase 3:**
- [ ] Install **OBS** and enable its WebSocket server (Tools → WebSocket Server Settings).
- [ ] Note your Twitch channel name and your Riot/Valorant install path.

**Every phase — the part only you can do:**
- [ ] Run it on your hardware and **test the physical behavior** (see test checklist per phase).
- [ ] Paste any errors back to Claude Code to fix.
- [ ] Confirm it works, then move to the next phase.

---

## Part B — What Claude Code does, and roughly how long

| Phase | Claude Code writes | Your setup + testing | Calendar (realistic) |
|---|---|---|---|
| 0 — Talk loop + launcher | ~10–20 min | drivers/audio/model fiddling | 1 evening → 1 weekend |
| 1 — Kill switches + journal | ~30–60 min | test the switches | 1 evening |
| 2 — Claude dispatch | ~30–60 min | API key + test a job | 1 evening |
| 3 — Tools + Valorant routine | ~1–3 hrs | OBS/Twitch/game wiring | 1 weekend |
| 4 — Screen + macro | ~1–3 hrs | input-injection testing | 1 weekend+ |
| 5 — HUD / streaming / voice | open-ended | open-ended | as you like |

**To a solid daily-driver Jarvis (Phases 0–3): a few weekends.** The *writing* is fast — the
long pole is testing on real hardware and the error-fix cycles on fast-changing voice libraries.
Treat Claude Code as a fast pair-programmer, not a vending machine.

---

## Part C — Exact prompts to paste into Claude Code

Paste one per session, in order. Each tells it to plan first and stop after the phase.

**▶ Phase 0**
```
Read CLAUDE.md in full — it's the source of truth for this project. This is a phased build:
do ONLY Phase 0, then stop. First enter plan mode and propose how you'll structure the repo
and implement Phase 0 (the nvidia-smi GPU auto-detect launcher + the wake→STT→LLM→TTS voice
loop). Use the existing jarvis_phase0.py as the foundation. The voice libraries (RealtimeSTT,
Kokoro) change often — don't trust your memory; verify calls against current docs or isolate
and flag them for me to test. Wait for my approval before coding. When it works, create a
proper .gitignore (.venv, model files, .env, audio output) and make the initial commit.
```

**▶ Phase 1**
```
Phase 1 only, per CLAUDE.md: the Supervisor process + both kill switches + journaling.
CRITICAL: the kill paths must NOT route through the LLM. Build killswitch.ahk (STOP =
Ctrl+Alt+Space; FORGET = hold Ctrl+Alt+Shift+K for 2s) writing to the signal file, and the
Python watcher that acts on it. FORGET wipes working memory but never the journal or routines.
Add "reload from journal." Plan first, wait for approval, then code, then commit. Stop after.
```

**▶ Phase 2**
```
Phase 2 only, per CLAUDE.md: when I ask it to build something, dispatch a headless Claude Code
job and notify me when done (desktop notification; phone optional via ntfy). Read the Anthropic
key from .env — never hardcode. Add a budget cap so a runaway job can't rack up cost. Plan
first, wait for approval, code, commit, stop.
```

**▶ Phase 3**
```
Phase 3 only, per CLAUDE.md: add Playwright (browser), obs-websocket (OBS control), web search
GATED behind an explicit trigger (not in the default toolset), and the routine engine. Then
build the "livestream Valorant" routine: launch Riot/Valorant, start OBS streaming, open Twitch
chat in a browser. HARD RULE: never send mouse/keyboard INTO Valorant — only launch it and
drive OBS/browser. Taught routines persist in a config separate from working memory. Plan,
approve, code, commit, stop.
```

**▶ Phases 4 & 5** — when you're ready, just say:
`Phase 4 only, per CLAUDE.md` (screen capture + input injection) / `Phase 5 only, per CLAUDE.md`
(HUD, avatar/streaming, voice cloning). Same plan-approve-code-commit-stop rhythm.

---

## Part D — What to test by hand, per phase

- **0:** Say "Hey Jarvis" → does it hear, transcribe, reply, and speak? Tune mic + pick a voice.
- **1:** Does `Ctrl+Alt+Space` cut speech instantly? Does holding the FORGET combo wipe memory
  while a quick tap does nothing? Does "reload from journal" restore the conversation?
- **2:** "Jarvis, build me a small script that…" → does it produce files and notify you when
  done? Watch the cost meter the first time.
- **3:** "Jarvis, livestream Valorant" → does it launch the game, start OBS, and open Twitch
  chat? Teach it a new step and confirm the routine persists after a restart.
