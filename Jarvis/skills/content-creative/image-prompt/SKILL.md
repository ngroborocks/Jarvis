---
name: image-prompt
description: Craft prompts for image generation.
---

# Image Prompt

Craft detailed prompts for an image generator (subject, style, lighting,
composition, negative prompts). Generation itself is not wired — this produces
the PROMPT, which Neil can paste into his tool of choice, or save to the vault.

## How it's handled (smart lane)

This is open-ended text generation, so it routes to the **brain**: the local
model in persona for quick turns, escalating to the **smart lane** (Claude, via
`code_dispatch` / dispatch) for anything long or high-stakes. No dedicated tool —
the capability IS the model. Output can be saved to the vault on request
(`note_add` → `vault/raw/`).

## Failure modes (all spoken)

- Local model unavailable → the brain falls back to `llm.think`, which already
  degrades to a spoken line rather than going mute (never a traceback).

## TODO
- Wire an actual image backend behind a gated tool if/when Neil picks one.
