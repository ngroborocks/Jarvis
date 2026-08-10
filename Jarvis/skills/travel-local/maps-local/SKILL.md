---
name: maps-local
description: Find places and directions; open maps.
tools: browser_tab, web_search
---

# Maps & Local

Find places, directions, and nearby options by REUSING existing tools:
- `browser_tab` to open Google/Apple Maps for a place or route.
- `web_search` (gated) for "best X near Y" / opening-hours style lookups.

## Gating (rule #6)
`web_search` is gated (explicit trigger); `browser_tab` opens a tab only.

## Failure modes (all spoken)
- No result → an explicit spoken line from `web_search`; never silent.

## TODO
- A gated geocoding/places tool if Neil wants structured results read aloud.
