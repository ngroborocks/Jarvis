# Jarvis — a local-first voice assistant for Windows

Jarvis is an always-on desktop assistant you talk to. It hears a wake word,
understands plain English with a **local** language model (no cloud required),
and does real things on the PC through a library of tools: opening apps,
controlling the browser and OBS, searching files, reading the screen, and
handing large coding jobs to Claude Code.

It's designed to be **honest**: an "honesty chokepoint" checks every reply
against the real tool results, so Jarvis says "that didn't work, sir" instead
of claiming success. Every conversation turn is logged as a trace, and graded
traces are used to fine-tune (QLoRA) the local model, so it gets better at its
own job over time.

---

## ▶ Run me

From this folder, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File run_me.ps1
```

That's the only step. The script creates the Python environment, installs
packages, writes a default config, downloads the local model with Ollama, and
starts Jarvis. Then say **"Hey Jarvis"** and talk.

**Before the first run you need:** Windows 10/11, a microphone,
[Python 3.11](https://www.python.org/downloads/),
[Ollama](https://ollama.com), and
[espeak-ng](https://github.com/espeak-ng/espeak-ng/releases) (used for speech).
An NVIDIA GPU is strongly recommended. API keys are optional and go in
`Jarvis\.env`.

**Kill switches** (they work even if the model hangs):
`F5` stop talking · `F6` forget the conversation · `F8` shut down instantly.

---

## How it works

```
 mic ─► wake word ─► speech-to-text ─► local LLM brain ─► tools ─► honesty check ─► text-to-speech
        (openWakeWord)  (faster-whisper)   (Ollama / Qwen3)          (real results)    (Kokoro)
                                               │
                                               └─► hard coding jobs → Claude Code (headless, budget-capped)
```

- **Supervisor** owns every process and the kill switches. Kill switches never
  go through the AI, so they always work.
- **Two-GPU split:** the big card runs the brain; the smaller card runs voice
  and vision.
- **Skill cache:** commands that have been verified once replay instantly.
- **New features ship switched off** behind `JARVIS_*` flags until tested live.

## What's in this repo

| Folder | What it is |
|---|---|
| [`Jarvis/`](Jarvis/) | The assistant itself: supervisor, voice, brain, tools, skills, tests. Detailed phase-by-phase notes are in [`Jarvis/README.md`](Jarvis/README.md). |
| [`training/`](training/) | The fine-tuning pipeline: dataset building, teacher grading, QLoRA training, evaluation. |
| [`docs/`](docs/) | Design spec, research notes, build runbook, test checklist. |
| [`BAKEOFF_RESULTS.md`](BAKEOFF_RESULTS.md) | Head-to-head results of candidate brain models on a 150-task test set. |

## Running the tests

```powershell
cd Jarvis
.venv\Scripts\python.exe -m tests.test_vault
```

Each file in `Jarvis/tests/` runs the same way (`-m tests.<name>`).

## License

MIT — see [LICENSE](LICENSE). "Jarvis" is a working name for a personal project.
