---
name: email-triage
description: Summarize the unread inbox and flag priority mail (Gmail, read-only).
tools: email_triage, email_brief
---

# Email Triage

Read-only Gmail triage: summarize the unread inbox and read the messages that
look like they need attention FIRST. Backed by `tools/gmail.py`, which reuses the
single Gmail boundary in `copilot/google_workspace.py` (no duplicate API code).

## How it works

- **Triage** — `email_triage()` fetches unread inbox metadata via
  `gw.unread_messages()`, then splits it:
  - **Priority** — a **VIP sender** (name/address substring from the `EMAIL_VIP`
    env var, comma list) **or** an urgent-sounding subject (urgent / invoice /
    deadline / payment / action required / …). Read first, with a count.
  - **Rest** — the remaining unread, summarized after (top few).
  - Nothing flagged → a plain "N unread, nothing urgent" with the latest senders.
- **Plain brief** — `email_brief()` is the un-prioritized summary (latest unread
  senders + subjects), for when you just want the list.

## Read-only (Phase 7 hard rule)

The Google scopes are **read-only** — triage summarizes and flags, it never
sends, deletes, or modifies mail. "Send an email" is a separate, deliberate act:
the voice loop opens a Gmail **compose window** ready to type (act-like-Neil),
which keeps a human in the loop instead of auto-sending.

## Gating (rule #6)

Both tools register `gated=True` and are NOT in `brain/agent._SAFE_TOOLS`, so the
local model cannot reach Gmail on its own. They run only via the explicit voice
fast-path ("check my email", "read my email", "any new mail" — see
`voice/loop.py`), which sets `allow_gated=True`.

## Connection

Needs Google OAuth: set `GOOGLE_CALENDAR_CREDENTIALS` to a Desktop-app OAuth
client JSON path (shared with the `calendar` skill — same credential). Setup
steps are at the top of `copilot/google_workspace.py`. **Until connected**, the
voice fast-path degrades to opening Gmail in a browser tab and says so — it never
errors. Optional: `EMAIL_VIP` (comma list of sender substrings; blank = no VIPs).

## Voice triggers (deterministic fast-path in voice/loop.py)

- "check my email", "read my email", "any new mail", "unread email", "open my inbox"
- "send an email" / "compose an email" → opens a compose window (not auto-send)

## TODO

- Draft replies (confirm-gated) once a send scope is deliberately added.
- Optional: per-sender mute / "skip newsletters" filtering before triage.
