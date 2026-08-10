---
name: smart-home
description: Control smart-home devices. (DEFERRED — needs a hub + write scope.)
---

# Smart Home

Control smart-home devices (lights, plugs, thermostat) by voice.

## Status: DEFERRED — external write scope, no integration wired

Controlling a device is an external **WRITE** and needs a hub/platform
integration (Home Assistant, SmartThings, Hue, etc.) plus credentials — none is
configured. Per the batch rules this is **not built unattended**; it's flagged as
a confirm-gated TODO.

When built it must: register `gated=True`, stay out of `_SAFE_TOOLS`, run only via
explicit triggers, and put any irreversible/physical action (locks, garage,
heating) behind the **confirm gate**.

Until then Jarvis does NOT control smart-home devices.

## TODO
- Integrate a hub (e.g. Home Assistant REST) behind a gated, confirm-gated tool
  (needs Neil's setup + sign-off).
