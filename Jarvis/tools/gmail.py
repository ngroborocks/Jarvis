"""
Email triage (Communication batch — Gmail, READ-ONLY).

Backend: the single Gmail boundary in copilot/google_workspace.py — this module
adds NO API code, it REUSES gw.unread_messages() and gw.email_summary(). The
"triage" value over the plain summary is prioritisation: it flags messages that
look like they need attention (a VIP sender, or an urgent-sounding subject) and
reads those first, then the rest.

GATED (rule #6 / batch rule: external/network calls go through the gate). Both
tools register with gated=True and are reachable only via an explicit trigger —
the voice loop's "check my email" fast-path sets allow_gated=True, exactly like
weather/news. They are NOT in brain/agent._SAFE_TOOLS, so the local model can't
reach the network on its own.

Read-only by Phase 7 hard rule: triage summarises and flags, it never sends,
deletes or modifies. Sending stays the confirm-gated "open a compose window"
act-like-Neil path in voice/loop.py.

Priority signal:
- VIP senders — substrings (name or address) from the EMAIL_VIP env var (comma
  list, e.g. "boss@acme.com, mum, accountant"); blank = no VIPs.
- Urgent subjects — a fixed keyword list (urgent / invoice / deadline / ...).
Everything degrades to a clean spoken message when Google isn't connected.
"""

import os

from tools import registry
from copilot import google_workspace as gw

# Subject words that mark a message as needing attention.
_URGENT = ("urgent", "asap", "important", "action required", "action needed",
           "payment", "invoice", "overdue", "deadline", "final notice",
           "past due", "security alert", "verify your", "suspended")


def _vips() -> list[str]:
    """VIP sender substrings from EMAIL_VIP (lowercased)."""
    return [v.strip().lower() for v in os.getenv("EMAIL_VIP", "").split(",")
            if v.strip()]


def _is_priority(msg: dict, vips: list[str]) -> bool:
    hay = f"{msg.get('sender', '')} {msg.get('email', '')}".lower()
    if any(v in hay for v in vips):
        return True
    subj = msg.get("subject", "").lower()
    return any(k in subj for k in _URGENT)


def _triage(messages: list[dict], vips: list[str]) -> str:
    """Pure formatter — split into priority vs rest and speak priority first."""
    if not messages:
        return "Inbox is clear, sir — no unread mail."
    prio, rest = [], []
    for m in messages:
        (prio if _is_priority(m, vips) else rest).append(m)
    line = lambda m: f"{m['sender']}: {m['subject']}"
    if prio:
        out = (f"{len(prio)} need your attention, sir: "
               + "; ".join(line(m) for m in prio) + ".")
        if rest:
            out += (f" Plus {len(rest)} other unread, latest: "
                    + "; ".join(line(m) for m in rest[:3]) + ".")
        return out
    bits = "; ".join(line(m) for m in messages[:5])
    return (f"{len(messages)} unread, sir, nothing flagged urgent. "
            f"Latest: {bits}.")


def email_triage(max_n: int = 8) -> str:
    """Summarise the unread inbox, flagging priority messages first."""
    try:
        n = int(max_n)
    except (TypeError, ValueError):
        n = 8
    try:
        data = gw.unread_messages(n)
    except gw.NotConnected as e:
        return str(e)
    return _triage(data["messages"], _vips())


# GATED — rule #6. Reachable only via an explicit trigger (allow_gated=True).
registry.register("email_triage", email_triage, gated=True,
                  description="GATED unread-inbox triage: summarise + flag "
                              "priority mail (Gmail, read-only; explicit "
                              "trigger only).")
registry.register("email_brief", gw.email_summary, gated=True,
                  description="GATED plain unread-inbox summary (Gmail, "
                              "read-only; explicit trigger only).")
