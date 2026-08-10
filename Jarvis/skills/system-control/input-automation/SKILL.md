---
name: input-automation
description: Click, type, and scroll on screen.
tools: screen_click, screen_type, screen_press, screen_scroll
---

# Input Automation

Drive the mouse/keyboard by REUSING the Computer-Control-Loop hands
(`tools/screen_control.py`) — no new input code:
- `screen_click` — vision-located click (danger targets confirm-gated INSIDE the
  tool).
- `screen_type` / `screen_press` / `screen_scroll` — type text, press keys, scroll.
- Background, window-targeted typing is also available via `inject_type` /
  `inject_keys` (`tools/input_inject.py`).

## Safety (already enforced in the tools)
- Refuses Valorant (rule #2) and Jarvis's own windows (rule #8).
- Destructive on-screen targets are confirm-gated within `screen_control.py`.
- F5 STOP halts any in-progress action.

These tools are NOT in `_SAFE_TOOLS` except `screen_click`; typing/keys run via
the explicit Computer-Control-Loop / "type X into Y" paths.

## Failure modes (all spoken)
- No element found / blocked target → a spoken line from the tool, never a crash.

## TODO
- None — primitives are live; the planner sequences them (Computer Control Loop).
