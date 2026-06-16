---
name: writing
description: Draft prose: posts, emails, copy, scripts.
---

# Writing

Draft prose — posts, captions, emails, copy, short scripts — in a requested tone.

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
- Reuse `email-triage`'s compose path when the draft is an email.
