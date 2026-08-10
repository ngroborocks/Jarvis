---
name: screen-read
description: Capture and describe what's on screen.
tools: screen_capture, screen_describe
---

# Screen Read

See what's on the monitor by REUSING the Computer-Control-Loop eyes
(`tools/screen.py`):
- `screen_capture` — grab a screenshot.
- `screen_describe` — local VLM (qwen2.5vl) describes the screen / reads text.

Both already exist; this skill just documents them as the "look at my screen"
capability. Read-only (perceive step of the loop).

## Failure modes (all spoken)
- VLM/model unavailable → a spoken line from `tools/screen.py`, never a crash.

## TODO
- "Read me the text in region X" once region cropping is wired.
