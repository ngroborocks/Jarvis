"""
Communication batch tests — email-triage, calendar.

Pure-Python, NO network: the Google boundary (copilot/google_workspace.py) is
monkeypatched, so triage prioritisation, gating, the not-connected fallback
message, and the skill<->tool wiring are all exercised offline. Run from the
code dir:
    python -m tests.test_skills_communication
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry, bootstrap, gmail, gcal  # noqa: F401
from copilot import google_workspace as gw
from skills import registry as skill_registry


_FAKE_UNREAD = {
    "messages": [
        {"sender": "Boss", "email": "boss@acme.com", "subject": "Q3 numbers"},
        {"sender": "Newsletter", "email": "no-reply@news.io",
         "subject": "Your weekly digest"},
        {"sender": "Bank", "email": "alerts@bank.com",
         "subject": "URGENT: verify your account"},
    ],
    "total": 3,
}


# --- email triage ------------------------------------------------------------
def test_triage_flags_vip_and_urgent():
    os.environ["EMAIL_VIP"] = "boss@acme.com"
    try:
        out = gmail._triage(_FAKE_UNREAD["messages"], gmail._vips())
    finally:
        os.environ.pop("EMAIL_VIP", None)
    # Boss (VIP) + Bank (urgent subject) flagged; newsletter is not.
    assert "2 need your attention" in out
    assert "Boss: Q3 numbers" in out
    assert "Bank: URGENT" in out
    assert "1 other unread" in out and "Newsletter" in out
    print("ok  triage flags VIP sender + urgent subject, defers the rest")


def test_triage_nothing_urgent():
    msgs = [{"sender": "Friend", "email": "f@x.com", "subject": "lunch?"}]
    out = gmail._triage(msgs, [])
    assert "nothing flagged urgent" in out and "Friend: lunch?" in out
    print("ok  triage with nothing urgent reads a plain list")


def test_triage_empty_inbox():
    assert "Inbox is clear" in gmail._triage([], [])
    print("ok  triage on empty inbox says inbox clear")


def test_email_triage_gated():
    gw.unread_messages = lambda max_n=8: _FAKE_UNREAD
    # Gated: refused without explicit opt-in.
    try:
        registry.run("email_triage")
        assert False, "email_triage ran without allow_gated"
    except registry.ToolError:
        pass
    out = registry.run("email_triage", allow_gated=True)
    assert "need your attention" in out
    print("ok  email_triage is gated; runs via explicit opt-in")


def test_email_triage_not_connected():
    # When Google isn't connected, gw raises NotConnected -> spoken message,
    # no network. Force the not-connected path regardless of the real .env.
    def _raise(max_n=8):
        raise gw.NotConnected(gw._NOT_SET_MSG)
    gw.unread_messages = _raise
    out = registry.run("email_triage", allow_gated=True)
    assert "isn't connected" in out
    print("ok  email_triage degrades cleanly when Google isn't connected")


# --- calendar ----------------------------------------------------------------
def test_calendar_brief_gated_and_delegates():
    gw.calendar_today = lambda: "Coming up, sir: 3:00 PM: standup."
    try:
        registry.run("calendar_brief")
        assert False, "calendar_brief ran without allow_gated"
    except registry.ToolError:
        pass
    out = registry.run("calendar_brief", allow_gated=True)
    assert "standup" in out
    print("ok  calendar_brief is gated; delegates to the calendar boundary")


# --- skill <-> tool wiring ---------------------------------------------------
def test_skill_tools_registered():
    bootstrap.register_all()
    disc = skill_registry.discover()
    for name, expected in (("email-triage", ("email_triage", "email_brief")),
                           ("calendar", ("calendar_brief",))):
        s = disc[name]
        assert s.tools == expected, f"{name} tools: {s.tools}"
        for tool in s.tools:
            t = registry.get(tool)
            assert t is not None, f"{name} tool {tool!r} unregistered"
            assert t.gated, f"{name} tool {tool!r} should be gated"
    print("ok  email-triage/calendar SKILL.md tools: registered + gated")


_TESTS = [
    test_triage_flags_vip_and_urgent,
    test_triage_nothing_urgent,
    test_triage_empty_inbox,
    test_email_triage_gated,
    test_email_triage_not_connected,
    test_calendar_brief_gated_and_delegates,
    test_skill_tools_registered,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} COMMUNICATION-BATCH TESTS PASSED")
