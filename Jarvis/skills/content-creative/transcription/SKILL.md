---
name: transcription
description: Transcribe audio files to text.
tools: transcribe_file
---

# Transcription

Turn an audio file into text by REUSING the faster-whisper stack the voice loop
already runs (`tools/transcribe.py`, `JARVIS_STT_MODEL`). Read-only, local — no
network, no spend.

## How it works
- `transcribe_file(path)` lazily loads a cached Whisper model (CPU/int8 by
  default via `JARVIS_TRANSCRIBE_DEVICE`, so it doesn't fight the live STT model
  for the GPU), transcribes, and returns the text.

## Safety + gating
- Refuses any path inside the protected Jarvis folder (rule #8).
- Explicit "transcribe this file" action — NOT in `_SAFE_TOOLS`.

## Failure modes (all spoken, never silent)
- No path → asks which file. Missing file → "I can't find that file."
- Protected path → spoken rule-#8 refusal.
- Model load / unreadable audio → a spoken ToolError, never a traceback.
- No speech detected → explicit "came back empty" line (never silent).

## TODO
- Accept a YouTube/URL source by downloading audio first (gated network).
