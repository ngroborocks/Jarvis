---
name: music
description: Open/control music playback.
tools: app_open
---

# Music

Open the music app by REUSING `app_open` ("open Spotify").

## Optional add-on (gated, needs keys + OAuth)
Direct **play / pause / skip / search** uses the Spotify Web API and requires
`SPOTIFY_CLIENT_ID` + `SPOTIFY_CLIENT_SECRET` and an OAuth consent (same shape as
the Google link). Playback control is an external **account action**, so it would
register `gated=True` and run only via explicit triggers. **Not built here** (no
keys/OAuth wired) — flagged as a gated TODO; opening the app works today.

## Failure modes (all spoken)
- App not found → a spoken line from `app_open`, never a traceback.

## TODO
- Gated Spotify control (play/pause/skip/search) once keys + OAuth are set.
