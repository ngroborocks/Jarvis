---
name: video-prep
description: Plan scripts, shot lists, and stream scenes.
---

# Video Prep

Plan video/stream content: scripts, hooks, shot lists, chapter markers. For
live streaming, the **OBS** tools already exist (`obs_scene`, `obs_start_stream`,
`obs_stop_stream`) and the "livestream Valorant" routine chains them.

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
- Generate an OBS scene plan that the routine engine can execute.
