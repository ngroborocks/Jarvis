---
name: network
description: Report local network info.
tools: network_info
---

# Network

Report this machine's network identity via `network_info` (`tools/netinfo.py`):
hostname + local IP address(es). Read-only stdlib `socket` — no traffic, no
scanning, in `_SAFE_TOOLS`.

## Scope / safety
Deliberately does **not** scan the LAN, probe ports, or touch other devices
(that would be intrusive). It only reports THIS machine's basics.

## Failure modes (all spoken, never silent)
- Can't resolve a local IP → reports the hostname and says so explicitly.
- Lookup error → a spoken line, never a traceback.

## TODO
- Optional gated public-IP / geolocation lookup (explicit trigger) if Neil wants it.
