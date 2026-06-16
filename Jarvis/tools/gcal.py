"""
Calendar brief (Communication batch — Google Calendar, READ-ONLY).

Backend: the single Google-Calendar boundary in copilot/google_workspace.py —
this module adds NO API code, it REUSES gw.calendar_today() (built on
gw.upcoming_events()). It exists so the calendar skill has a registry tool the
gated path can call and the SKILL.md can name.

GATED (rule #6 / batch rule). Registered with gated=True; reachable only via an
explicit trigger — the voice loop's calendar fast-path sets allow_gated=True.
NOT in brain/agent._SAFE_TOOLS, so the local model can't reach Google on its own.

Read-only by Phase 7 hard rule: it briefs the day, it never creates or edits
events. Scheduling/rescheduling would be a separate confirm-gated build.
Degrades to a clean spoken message when Google isn't connected.
"""

from tools import registry
from copilot import google_workspace as gw


def calendar_brief(_: str | None = None) -> str:
    """Spoken brief of today's upcoming calendar events."""
    return gw.calendar_today()


# GATED — rule #6. Reachable only via an explicit trigger (allow_gated=True).
registry.register("calendar_brief", calendar_brief, gated=True,
                  description="GATED brief of today's upcoming calendar events "
                              "(Google Calendar, read-only; explicit trigger "
                              "only).")
