---
name: translation
description: Translate text between languages.
tools: translate
---

# Translation

Translate text between languages via the **local model** (`tools/translate.py`) —
offline, no network, no Claude spend. Reuses the same one-shot Ollama pattern as
the research lane and never touches conversation memory.

## How it works
- `translate(spec)` where spec is `TEXT to LANGUAGE`
  (e.g. "translate good morning to Italian"). It parses the target language off
  the end and asks the local model for ONLY the translation.

## Gating
Local model call — runs via the explicit "translate …" trigger. Kept OUT of
`_SAFE_TOOLS` so the local model never calls itself recursively.

## Failure modes (all spoken, never silent)
- No text / no target language → asks for the missing half with an example.
- Ollama down / model missing → a spoken ToolError, never a traceback.
- Empty model reply → an explicit "nothing back" line.

## TODO
- Auto-detect source language readout; phrase-by-phrase mode for long text.
