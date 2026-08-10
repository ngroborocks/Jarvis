---
name: brainstorm
description: Generate and riff on ideas.
---

# Brainstorm

Rapidly generate, riff on, and cluster ideas for a prompt ("give me ten angles
for X").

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
- Optionally drop the idea list into the vault as a linked note for later.
