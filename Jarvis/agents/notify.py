"""
Notify-on-done for dispatched jobs (Phase 2).

Two channels, both optional and isolated (CLAUDE.md rule #4 — external services
behind a function). Every call is wrapped so a notification failure can never
break the job that just succeeded:
  - desktop : Windows toast via `winotify` (optional dependency; falls back to
              a console line if it isn't installed)
  - phone   : ntfy.sh HTTP POST via stdlib urllib (only if NTFY_TOPIC is set)

The spoken "done, sir" announcement is handled separately by the voice loop's
speak(); this module is the silent, away-from-desk path.
"""

import urllib.request

from agents import config

try:
    from winotify import Notification
    _HAS_WINOTIFY = True
except ImportError:
    _HAS_WINOTIFY = False


def _desktop(title: str, message: str) -> None:
    if not _HAS_WINOTIFY:
        print(f"[notify] (desktop) {title}: {message}")
        return
    try:
        toast = Notification(app_id="Jarvis", title=title, msg=message)
        toast.show()
    except Exception as e:                       # never let a toast crash a job
        print(f"[notify] desktop toast failed: {e}")


def _phone(title: str, message: str) -> None:
    if not config.NTFY_TOPIC:
        return                                   # phone push disabled
    try:
        url = f"{config.NTFY_SERVER.rstrip('/')}/{config.NTFY_TOPIC}"
        req = urllib.request.Request(
            url,
            data=message.encode("utf-8"),
            headers={"Title": title, "Priority": "default"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:                        # ntfy down / offline — ignore
        print(f"[notify] phone push failed: {e}")


def send(title: str, message: str) -> None:
    """Fire both notification channels (each is best-effort)."""
    _desktop(title, message)
    _phone(title, message)
