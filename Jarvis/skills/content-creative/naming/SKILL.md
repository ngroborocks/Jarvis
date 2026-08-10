---
name: naming
description: Propose names for products, projects, files.
---

# Naming

Propose candidate names (products, projects, characters, files) with a short
rationale each, and check the shortlist against obvious clashes on request
(gated `web_search`).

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
- Optional domain/handle availability check (gated network, explicit trigger).
