"""
Gmail + Google Calendar (Phase 7 keyed integration — READ-ONLY scopes).

Auth: one OAuth "installed app" client shared by both APIs (the CLAUDE.md
plan). Setup (one-time, Neil):
  1. console.cloud.google.com -> create/select a project
  2. Enable the "Gmail API" and "Google Calendar API"
  3. Credentials -> Create credentials -> OAuth client ID -> Desktop app
  4. Download the JSON, save it OUTSIDE the repo, e.g.
       C:\\Users\\NEILG\\jarvis_google_oauth.json
  5. .env:  GOOGLE_CALENDAR_CREDENTIALS=C:\\Users\\NEILG\\jarvis_google_oauth.json
  6. First use opens a browser consent screen once; the token is cached at
     ~\\jarvis_google_token.json (also outside the repo) and auto-refreshes.

Scopes are read-only by Phase 7 hard rule — Jarvis can summarize but cannot
send, delete, or modify. Sending would be a separate confirm-gated build.
Everything degrades to a clean spoken message when credentials are missing.
"""

import os
from datetime import datetime, timedelta, timezone

_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly",
           "https://www.googleapis.com/auth/calendar.readonly"]
_TOKEN_PATH = os.path.join(os.path.expanduser("~"), "jarvis_google_token.json")

_NOT_SET_MSG = ("Google isn't connected yet, sir. Put your OAuth client JSON "
                "path in GOOGLE_CALENDAR_CREDENTIALS — the steps are at the "
                "top of copilot slash google underscore workspace dot py.")


class NotConnected(Exception):
    pass


def _creds():
    creds_path = os.getenv("GOOGLE_CALENDAR_CREDENTIALS", "").strip()
    if not creds_path or not os.path.exists(creds_path):
        raise NotConnected(_NOT_SET_MSG)
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    if os.path.exists(_TOKEN_PATH):
        try:
            creds = Credentials.from_authorized_user_file(_TOKEN_PATH, _SCOPES)
        except Exception:
            creds = None
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:
            creds = None
    if creds is None or not creds.valid:
        # Interactive consent — opens a browser ONCE on Neil's machine.
        flow = InstalledAppFlow.from_client_secrets_file(creds_path, _SCOPES)
        creds = flow.run_local_server(port=0, open_browser=True)
        try:
            with open(_TOKEN_PATH, "w", encoding="utf-8") as f:
                f.write(creds.to_json())
        except OSError:
            pass
    return creds


def upcoming_events(hours: int = 18, max_n: int = 8) -> list[dict]:
    """Structured list of upcoming calendar events. Raises NotConnected if no creds.

    Single Google-Calendar fetch boundary — the spoken summary and any future
    skill (calendar brief, day planning) build on this so the API code lives in
    one place. Each item: {"when": "3:00 PM"|"all day", "summary": str}.
    """
    creds = _creds()
    from googleapiclient.discovery import build
    svc = build("calendar", "v3", credentials=creds, cache_discovery=False)
    now = datetime.now(timezone.utc)
    end = (now + timedelta(hours=hours))
    items = svc.events().list(
        calendarId="primary", timeMin=now.isoformat(),
        timeMax=end.isoformat(), singleEvents=True,
        orderBy="startTime", maxResults=max_n).execute().get("items", [])
    events = []
    for ev in items:
        start = ev["start"].get("dateTime", ev["start"].get("date", ""))
        try:
            when = datetime.fromisoformat(start).astimezone().strftime(
                "%I:%M %p").lstrip("0")
        except ValueError:
            when = "all day"
        events.append({"when": when, "summary": ev.get("summary", "(untitled)")})
    return events


def calendar_today() -> str:
    """Spoken summary of today's remaining calendar events."""
    try:
        events = upcoming_events()
    except NotConnected as e:
        return str(e)
    if not events:
        return "Nothing on the calendar for the rest of the day, sir."
    bits = [f"{e['when']}: {e['summary']}" for e in events]
    return f"Coming up, sir: {'; '.join(bits)}."


def unread_messages(max_n: int = 5) -> dict:
    """Structured unread inbox. Raises NotConnected if no creds.

    Single Gmail fetch boundary — both the plain summary and the triage skill
    consume this so the API code is not duplicated. Returns
    {"messages": [{"sender", "email", "subject"}, ...], "total": int}.
    """
    creds = _creds()
    from googleapiclient.discovery import build
    svc = build("gmail", "v1", credentials=creds, cache_discovery=False)
    resp = svc.users().messages().list(
        userId="me", labelIds=["INBOX", "UNREAD"], maxResults=max_n).execute()
    out = []
    for m in resp.get("messages", []):
        full = svc.users().messages().get(
            userId="me", id=m["id"], format="metadata",
            metadataHeaders=["From", "Subject"]).execute()
        hdrs = {h["name"]: h["value"]
                for h in full.get("payload", {}).get("headers", [])}
        from_raw = hdrs.get("From", "?")
        sender = from_raw.split("<")[0].strip().strip('"')
        email = from_raw.split("<")[-1].rstrip(">").strip() if "<" in from_raw else from_raw
        out.append({"sender": sender or email, "email": email,
                    "subject": hdrs.get("Subject", "(no subject)")})
    return {"messages": out, "total": resp.get("resultSizeEstimate", len(out))}


def email_summary(max_n: int = 5) -> str:
    """Spoken summary of recent unread inbox messages (read-only)."""
    try:
        data = unread_messages(max_n)
    except NotConnected as e:
        return str(e)
    msgs = data["messages"]
    if not msgs:
        return "Inbox is clear, sir — no unread mail."
    bits = [f"{m['sender']}: {m['subject']}" for m in msgs]
    return f"{data['total']} unread, sir. Latest: {'; '.join(bits)}."


def connected() -> bool:
    p = os.getenv("GOOGLE_CALENDAR_CREDENTIALS", "").strip()
    return bool(p and os.path.exists(p))
