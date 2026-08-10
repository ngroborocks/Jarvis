---
name: gaming
description: Launch games and (optionally) check Steam stats.
tools: app_open
---

# Gaming

Launch and switch to games by REUSING `app_open` (`tools/desktop.py` /
`tools/launch.py`) — "open Steam", "launch <game>".

## Optional add-on (gated, needs a key)
Steam **library / playtime** lookups use the Steam Web API and require
`STEAM_API_KEY` (free). That's an external account call → it would register
`gated=True` and run only on an explicit trigger. **Not built here** (no key
wired); flagged as a gated TODO so launching works today without it.

## Safety (rule #2)
Launching Valorant is fine; Jarvis must never inject input INTO it.

## Failure modes (all spoken)
- Unknown app/game → a spoken "I couldn't find…" line from `app_open`.

## TODO
- Gated Steam Web API tool (playtime/library) once `STEAM_API_KEY` is set.
