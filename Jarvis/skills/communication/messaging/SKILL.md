---
name: messaging
description: Open messaging apps. (Sending = deferred.)
tools: app_open
---

# Messaging

Open a messaging app by REUSING `app_open` ("open Discord", "open WhatsApp").

## Status: SENDING is DEFERRED — external account write scope

Actually **sending** a message (Discord/SMS/WhatsApp/etc.) is an external,
account-touching WRITE — per the batch rules it is **not built unattended**. It
needs per-platform keys/auth (e.g. `DISCORD_BOT_TOKEN`) AND the confirm gate
before anything leaves the machine. Flagged as a confirm-gated TODO.

Until then Jarvis can OPEN the app so Neil sends it himself; it does not send on
his behalf.

## Failure modes (all spoken)
- App not found → a spoken line from `app_open`, never a traceback.

## TODO
- Confirm-gated Discord send (`DISCORD_BOT_TOKEN`) — needs Neil's sign-off.
