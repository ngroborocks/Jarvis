---
name: routine-builder
description: Teach and run named routines.
---

# Routine Builder

Teach Jarvis named routines ("when I launch Valorant, also open Twitch chat") and
run them. This REUSES the existing routine engine (`routines/engine.py`):
`_teach` records a trigger→actions rule, `handle`/`_match` fire it, and
`routines/store.py` persists it. Already wired into the voice loop's taught-routine
fast-path — no new tool needed.

## Persistence / FORGET
Routines are persistent config and are NOT wiped by FORGET-ALL (memory tier 2),
so taught behaviour survives a wipe.

## Failure modes (all spoken)
- Unparseable teach phrase / no matching routine → an explicit spoken line from
  the engine; never silent.

## TODO
- A spoken "list my routines" + edit/remove flow (remove = confirm-gated).
