---
name: streaming-control
description: Start/stop streams and switch scenes (OBS).
tools: obs_start_stream, obs_stop_stream, obs_scene
---

# Streaming Control

Drive OBS by REUSING the existing tools (`tools/obs.py`): `obs_start_stream`,
`obs_stop_stream`, `obs_scene`. The Phase-3 "livestream Valorant" routine already
chains these via the routine engine.

## Safety (rule #2)
Jarvis may drive OBS/browser around a game but NEVER sends input INTO Valorant
(Vanguard). Starting/stopping a stream is an external-facing action — surfaced via
explicit voice triggers, not the model's own initiative.

## Failure modes (all spoken)
- OBS not running / obs-websocket unavailable → a spoken line from `tools/obs.py`,
  never a traceback.

## TODO
- Read back live stream status (viewers/bitrate) if obs-websocket exposes it.
