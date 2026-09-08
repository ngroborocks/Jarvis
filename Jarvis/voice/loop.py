"""
The turn loop: wake -> STT -> LLM -> TTS, one synchronous turn at a time.

Synchronous on purpose: we don't transcribe while we speak, so Jarvis can't
hear itself. The mic is also explicitly muted during TTS (CLAUDE.md rule #5).
Barge-in / streaming is a later phase.

Special commands are intercepted BEFORE reaching llm.think() so they never
route through the LLM (CLAUDE.md rule #1):
  "reload from journal" / "reload journal"  → llm.reload_journal()
  "Claude, <task>" / "dispatch ..."         → agents.dispatch (Phase 2)

Phase 1 Part B: after Jarvis speaks, the mic stays hot for FOLLOW_UP_TIMEOUT
seconds so Neil can reply without saying the wake word again. The inner loop
handles the conversational chain; the outer loop resumes wake detection once the
follow-up window times out or STOP fires.

Phase 2: a "Claude, ..." turn dispatches a headless Claude Code job (non-blocking
— it runs on a background thread). Jarvis speaks an immediate acknowledgement and
announces the result later via the on_done callback (speak + desktop/phone notify).
"""

import os
import re
import threading
import time
import traceback

from state import STOP
from brain import llm
from voice.stt import listen_for_followup
from voice import normalize
from agents import dispatch as agent_dispatch
from agents import notify
from routines import engine as routines
from tools import registry
from dispatch import dtrace
from ui import state_bus

# Explicit web-search triggers (rule #6: gated; only these phrases open the gate).
# Longest-first so the most specific prefix is stripped. Web search fires ONLY on
# one of these — there is no implicit/auto escalation here.
_WEBSEARCH_PREFIXES = (
    "deep search the web for", "deep search the internet for", "deep search for",
    "deep search", "search the web for", "search online for",
    "search the internet for", "search the web", "do a web search for",
    "do a search for", "search for", "search up", "look up", "google",
    "web search", "search",
)

# Force a specific AI provider for this query, bypassing the complexity router.
_AI_PROVIDER_PREFIXES = {
    "ask gemini": "gemini", "ask grok": "grok", "ask grock": "grok",
}

# Claude hand-off trigger (Phase 4B): "work on my X project" -> find dir -> dispatch.
_HANDOFF_PREFIXES = (
    "work on my", "work on the", "open my project", "dispatch to my",
    "hand off to claude", "give claude my",
)

# File access triggers (Phase 4A).
_FILE_SEARCH_PREFIXES = (
    "find my", "find a", "search for files", "search for a file",
    "look for a file", "where is my", "where's my",
)
_FILE_OPEN_PREFIXES = (
    "open my", "open the file", "open file",
)
_FILE_SUMMARIZE_PREFIXES = (
    "what does my", "what's in my", "summarize my", "summarise my",
    "read my", "read the file",
)

# Inbox trigger (Phase 4B).
_INBOX_TRIGGERS = (
    "read what i just dropped in", "read the inbox", "what did i drop in",
    "summarize the inbox", "check the inbox",
)

# Index refresh trigger (Phase 4B).
_INDEX_REFRESH_TRIGGERS = ("refresh your file index", "refresh the file index",
                            "rebuild your file index")

# Deep Learning Mode triggers (Phase 6). "learn" alone is too greedy — only the
# explicit forms below start a multi-hour background research run.
_LEARN_PREFIXES = ("learn everything about", "learn all about", "learn about",
                   "study up on", "study")
_KNOW_PREFIXES = ("what do you know about", "do you know about",
                  "what have you learned about", "what do you know on")
_LEARN_PROGRESS_TRIGGERS = ("learning progress", "research progress",
                            "study progress", "how is the learning",
                            "how's the learning", "how is the studying")
_LEARN_RESUME_TRIGGERS = ("resume learning", "continue learning",
                          "resume your study", "resume studying")
_LEARN_PAUSE_TRIGGERS = ("pause learning", "pause your study", "stop learning",
                         "stop studying")

# Typing into apps (Phase 4C input injection — keyword-only on purpose; the
# tool-calling model is NOT given this). "type <text> in/into <window>".
_TYPE_RE = re.compile(r"^type (?P<text>.+?) (?:in|into) (?:the )?(?P<win>.+)$",
                      re.I)

# Gmail / Calendar (Phase 7 keyed integration, read-only). These are checked
# BEFORE file ops in the chain — "open my email" must never become a file
# search (the collision that sent calendar requests to Wikipedia).
_CALENDAR_TRIGGERS = ("what's on my calendar", "what is on my calendar",
                      "my calendar today", "any meetings", "my schedule today",
                      "check my calendar", "open my calendar", "open calendar",
                      "open the calendar", "show my calendar")
_EMAIL_TRIGGERS = ("check my email", "check my mail", "read my email",
                   "any new email", "any new mail", "unread email",
                   "check my inbox", "open my email", "open my mail",
                   "open my inbox", "open gmail", "open my gmail",
                   "go check my email")
_EMAIL_SEND_TRIGGERS = ("send an email", "send email", "compose an email",
                        "write an email", "email someone", "draft an email")
# Words that LOOK like "open my <file>" but are services, never files.
_NOT_FILES = {"email", "mail", "gmail", "inbox", "calendar", "schedule",
              "browser", "spotify", "discord", "steam", "chrome", "youtube"}

# Multitask visibility: status of background Claude jobs + learning runs.
_JOBSTATUS_TRIGGERS = ("what are you working on", "job status", "task status",
                       "how are the jobs", "what's running", "what is running",
                       "task board", "how are the tasks")

# Autonomous task board: "new task <anything>" -> a Claude agent just does it.
_TASK_PREFIXES = ("new task", "add a task", "add task", "start a task",
                  "start task", "task")

# Planner (listen -> think -> step list -> execute). Routes: "play X [on
# youtube]", explicit "do this: ...", and multi-step "... then ..." commands.
_PLANNER_PREFIXES = ("do this", "multi step", "multistep", "plan this",
                     "play", "put on")
_THEN_RE = re.compile(r"^(open|search|go to|click|type|launch|start)\b.*\bthen\b",
                      re.I)


def _planner_goal(text: str) -> str | None:
    t = text.strip().lower().rstrip(".!?")
    for pre in ("do this", "plan this", "multi step", "multistep"):
        if t.startswith(pre):
            return text.strip()[len(pre):].strip(" :,")
    if t.startswith(("play ", "put on ")):
        return text.strip()
    if _THEN_RE.match(t):
        return text.strip()
    return None


# Browser tab-level control (acts like Neil at the keyboard).
_TAB_CLOSE_TRIGGERS = ("close the tab", "close this tab", "close that tab",
                       "close the current tab", "close tab")
_BROWSER_CLOSE_TRIGGERS = ("close the browser", "close chrome entirely",
                           "close the whole browser")

# Co-pilot briefing triggers (Phase 7).
_BRIEFING_TRIGGERS = ("how's everything", "how is everything", "daily briefing",
                      "morning briefing", "status report", "give me a briefing",
                      "how are things", "how's our app doing", "sitrep")

# Thought-log day summary (memory/thoughts/).
_DAY_SUMMARY_TRIGGERS = ("summarize your day", "summarize today",
                         "what did you do today", "what have you done today",
                         "recap your day", "recap today")

# Desktop control (Phase 4D): real window management + app/site opening.
_WINDOW_VERBS = (
    ("unminimize ", "window_restore"), ("un-minimize ", "window_restore"),
    ("restore ", "window_restore"), ("bring back ", "window_restore"),
    ("minimize ", "window_minimize"), ("maximize ", "window_maximize"),
    ("switch to ", "window_focus"), ("focus ", "window_focus"),
    ("pull up ", "window_focus"), ("close ", "window_close"),
)
_WINDOW_LIST_TRIGGERS = ("what windows are open", "list windows",
                         "list my windows", "what is open right now",
                         "what's open right now")
# Things "open/launch X" must NOT hijack: files ("my ..."), the Valorant
# routine chain, and the OBS stream routines.
_DESKTOP_OPEN_SKIP = ("my ", "the file", "valorant", "stream")
_TAB_RE = re.compile(
    r"^(?:a |an |another )?(?:new )?(?:chrome |browser |edge |opera )?"
    r"(?:tab|page|window|web page)"
    r"(?: in (?:chrome|edge|opera|the browser))?$")


_SITE_SEARCH_RE = re.compile(
    r"^(?:open |do |run )?(?:a |an )?search(?: on| for)? "
    r"(?P<site>youtube|amazon|google|reddit|github|twitch|spotify|maps)"
    r"(?: for| on)? (?P<q>.+)$")
_SITE_SEARCH_RE2 = re.compile(
    r"^search (?P<q2>.+) on (?P<site2>youtube|amazon|google|reddit|github|"
    r"twitch|spotify|maps)$")


def _desktop_intent(text: str) -> tuple[str, str] | None:
    """Map an utterance to a desktop tool: (tool_name, arg) or None."""
    t = text.strip().lower().rstrip(".?!, ")
    # site-specific search: "search youtube for lofi" / "search lofi on youtube"
    m = _SITE_SEARCH_RE.match(t) or _SITE_SEARCH_RE2.match(t)
    if m:
        g = m.groupdict()
        site = g.get("site") or g.get("site2")
        q = g.get("q") or g.get("q2")
        return ("browser_tab", f"{site} {q}")
    if any(k in t for k in _WINDOW_LIST_TRIGGERS):
        return ("window_list", "")
    for verb, tool in _WINDOW_VERBS:
        if t.startswith(verb):
            arg = t[len(verb):].strip()
            arg = re.sub(r"^(the |my )", "", arg)
            arg = re.sub(r"\s*(window|app|tab)$", "", arg).strip()
            if not arg:
                return None
            if tool == "window_close" and arg.startswith(("valorant", "vanguard")):
                return None                   # rule #2 — also enforced tool-side
            return (tool, arg)
    if t.startswith(("open ", "launch ", "start up ")):
        arg = t.split(" ", 1)[1].strip()
        arg = re.sub(r"^up ", "", arg)
        if _TAB_RE.match(arg):
            return ("browser_tab", "")
        if any(arg.startswith(s) for s in _DESKTOP_OPEN_SKIP):
            return None                       # files / routines own these
        arg = re.sub(r"^(a |an |the )", "", arg)
        return ("app_open", arg) if arg else None
    if t in ("new tab", "open new tab"):
        return ("browser_tab", "")
    return None

# Screen triggers (Phase 4C).
_SCREEN_CAPTURE_PREFIXES = ("take a screenshot", "screenshot", "capture my screen")
_SCREEN_DESCRIBE_PREFIXES = ("what's on my screen", "what is on my screen",
                              "describe my screen", "look at my screen")

# Wake-phrase stripper: STT text often still carries "Hey Jarvis," — every
# startswith-based trigger must match WITHOUT it (route_text in the turn loop).
_WAKE_RE = re.compile(r"^(?:hey |ok |okay |hi |yo )?jarvis[,!.]?\s+", re.I)

# Voice notes (2026-06-12): "add a note saying buy milk" — was the agent's
# favourite confabulation; now a real tool (tools/notes.py).
_NOTE_ADD_RE = re.compile(
    r"^(?:please\s+)?(?:add|make|take|write down|note down|jot down)\s*"
    r"(?:a\s+)?note[s]?\s*(?:saying|that|to|about|:)?\s*(?P<t>.+)$", re.I)
_NOTE_READ_TRIGGERS = ("read my notes", "read me my notes", "what are my notes",
                       "read back my notes", "my recent notes")


def _note_intent(text: str) -> tuple[str, str] | None:
    """('note_add', text) | ('note_read', '') | None."""
    t = text.strip().rstrip(".!?")
    if any(x in t.lower() for x in _NOTE_READ_TRIGGERS):
        return ("note_read", "")
    m = _NOTE_ADD_RE.match(t)
    if m:
        return ("note_add", m.group("t").strip())
    return None


# Voice tasks (mirrors notes): capture/list/complete to-dos in the vault.
_TASK_ADD_RE = re.compile(
    r"^(?:please\s+)?(?:add|make|create|new)\s+(?:a\s+|an\s+)?(?:task|to-?do)\s*"
    r"(?:saying|that|to|about|:)?\s*(?P<t>.+)$", re.I)
_TASK_DONE_RE = re.compile(
    r"^(?:please\s+)?(?:mark|set|check|cross)\s+(?:off\s+)?(?P<t>.+?)\s+"
    r"(?:as\s+)?(?:done|complete|completed|off|finished)\b.*$", re.I)
_TASK_DONE2_RE = re.compile(
    r"^(?:please\s+)?(?:complete|finish|cross off)\s+(?P<t>.+)$", re.I)
_TASK_LIST_TRIGGERS = ("list my tasks", "list tasks", "what are my tasks",
                       "my task list", "my to-do list", "my todo list",
                       "read my tasks", "show my tasks", "what tasks",
                       "what's on my list", "whats on my list")


def _task_intent(text: str) -> tuple[str, str] | None:
    """('task_add', text) | ('task_list', '') | ('task_done', spec) | None."""
    t = text.strip().rstrip(".!?")
    low = t.lower()
    if any(x in low for x in _TASK_LIST_TRIGGERS):
        return ("task_list", "")
    m = _TASK_DONE_RE.match(t) or _TASK_DONE2_RE.match(t)
    if m:
        return ("task_done", m.group("t").strip())
    m = _TASK_ADD_RE.match(t)
    if m:
        return ("task_add", m.group("t").strip())
    return None

# Screen control (Computer Control Loop, 2026-06-12): click/press/scroll by
# voice. "press X" is a KEY when X is a known key name, otherwise a click
# ("press the submit button" clicks; "press enter" presses).
_SC_WAKE_RE = _WAKE_RE
_SC_CLICK_RE = re.compile(
    r"^(?:please\s+)?(?:can you\s+|could you\s+|would you\s+)?"
    r"(?:click|tap|press|hit)\s+(?:on\s+)?(?:the\s+)?(?P<t>.+)$", re.I)
_SC_KEYS = ("enter", "return", "tab", "escape", "esc", "space", "spacebar",
            "up", "down", "left", "right", "page up", "page down", "home",
            "end", "backspace", "delete")
# A leading "use the cursor/mouse to|and|, ..." preamble — stripped so the real
# screen action underneath ("use the cursor, click the library button") still
# routes LOCALLY instead of leaking to the cloud smart lane.
_SC_CURSOR_PREAMBLE = re.compile(
    r"^(?:please\s+)?(?:can you\s+|could you\s+|would you\s+)?"
    r"(?:use|using|with|move|grab|take|control)\s+(?:the\s+|your\s+|my\s+)?"
    r"(?:cursor|mouse|pointer|trackpad)\b\s*(?:to|and|,|then)?\s*", re.I)
# "type X" at the current focus (the "type X into Y" form is the inject_type lane).
_SC_TYPE_RE = re.compile(
    r"^(?:please\s+)?(?:can you\s+|could you\s+|would you\s+)?"
    r"type\s+(?P<txt>.+)$", re.I)
# A click/tap whose verb appears AFTER a preamble we couldn't fully strip ("move
# your cursor down with the white background and click the G"). Only searched
# when the utterance clearly mentions the cursor/mouse, so a compound command
# like "open chrome and click login" is NOT hijacked into a single screen click.
_SC_CLICK_ANYWHERE_RE = re.compile(
    r"\b(?:click|tap)\s+(?:on\s+)?(?:the\s+)?(?P<t>.+)$", re.I)
_SC_SIGNAL_RE = re.compile(r"\b(?:cursor|mouse|pointer|trackpad)\b", re.I)
# Drop a trailing conversational clause from a click target ("click the G and
# tell me what happens" -> "the G"). Conservative: only clear clause boundaries,
# so a real "save and exit" button name survives.
_SC_TRAILING_CLAUSE = re.compile(
    r"\b(?:and then|then|so that|so i can|to see)\b", re.I)


def _screen_control_intent(text: str) -> tuple[str, str] | None:
    """('screen_click'|'screen_press'|'screen_scroll'|'screen_type', arg) or None.

    Screen / cursor / desktop CONTROL stays LOCAL — these route to the on-screen
    tools, NEVER the cloud smart lane (which has no screen access). A leading
    "use the cursor/mouse to ..." preamble is stripped first."""
    raw = _SC_WAKE_RE.sub("", text.strip()).rstrip(".!? ")
    had_cursor = bool(_SC_SIGNAL_RE.search(raw))  # cursor/mouse named anywhere
    t = raw
    while True:                                   # strip one or more cursor preambles
        stripped = _SC_CURSOR_PREAMBLE.sub("", t).strip()
        if stripped == t:
            break
        t = stripped
    low = t.lower()
    if re.search(r"\bscroll\b", low):             # "scroll down" anywhere
        d = "up" if "up" in low else "down"
        return ("screen_scroll", d)
    # Prefer a start-anchored click ("click the X"); else, only when the cursor
    # was explicitly mentioned, catch a click embedded after a preamble we
    # couldn't fully strip ("move your cursor down ... and click the G").
    m = _SC_CLICK_RE.match(t)
    if not m and had_cursor:
        m = _SC_CLICK_ANYWHERE_RE.search(t)
    if m:
        raw_t = m.group("t").strip()
        target = (_SC_TRAILING_CLAUSE.split(raw_t, 1)[0].strip() or raw_t)
        target = target.rstrip(".!? ")
        if target.lower() in _SC_KEYS:
            return ("screen_press", target.lower())
        return ("screen_click", target)
    mt = _SC_TYPE_RE.match(t)            # "type X" (not "type X into Y")
    if mt and not re.search(r"\b(in|into)\b", mt.group("txt"), re.I):
        return ("screen_type", mt.group("txt").strip().rstrip(".!? "))
    return None

# How long the mic stays hot after Jarvis speaks, so Neil can reply without the
# wake word. Bumped from 5s — gives more time to start a follow-up.
FOLLOW_UP_TIMEOUT = 10.0

# Phrases that trigger a journal reload (case-insensitive substring match).
_RELOAD_TRIGGERS = ("reload from journal", "reload journal", "reload the journal")

# Time/date questions answered deterministically from the system clock — never the
# LLM (it has no real clock and would hallucinate). Substring match, case-insensitive.
_TIME_TRIGGERS = ("what time", "what's the time", "whats the time", "the time is it",
                  "current time", "tell me the time", "got the time")
_DATE_TRIGGERS = ("what day", "what's the date", "whats the date", "what is the date",
                  "today's date", "todays date", "what's today", "whats today")

# Phrases that route a turn to Claude Code headless dispatch (Phase 2).
# Only the ADDRESS form counts (utterance starts with one of these): a bare
# "claude" substring match fired a paid headless job on any sentence that merely
# mentioned Claude (e.g. "what do you think of Claude?"), so dispatch must be the
# opening address, not an incidental mention.
_DISPATCH_PREFIXES = ("hey claude,", "hey claude", "claude,", "claude")

# Serializes TTS so a background job's done-announcement can't overlap a live
# turn's reply (both go through _say).
_speak_lock = threading.Lock()

# Brain Routing v2 (CLAUDE.md): give the local model tool-calling on the chat
# fallback path. JARVIS_AGENT_TOOLS=off reverts to plain chat.
_AGENT_TOOLS = os.getenv("JARVIS_AGENT_TOOLS", "on").strip().lower() in (
    "on", "1", "true", "yes")


def _is_reload(text: str) -> bool:
    t = text.lower()
    return any(trigger in t for trigger in _RELOAD_TRIGGERS)


def _datetime_reply(text: str) -> str | None:
    """Answer a time/date question from the real system clock, or None if it isn't
    one. Deterministic — no LLM (rule #1 spirit: don't let the model invent facts
    it can't know)."""
    t = text.lower()
    is_time = any(k in t for k in _TIME_TRIGGERS)
    is_date = any(k in t for k in _DATE_TRIGGERS)
    if not (is_time or is_date):
        return None
    now = time.localtime()
    clock = time.strftime("%I:%M %p", now).lstrip("0")        # e.g. "5:56 PM"
    day = time.strftime("%A, %B ", now) + str(int(time.strftime("%d", now)))  # "Monday, June 9"
    if is_time and is_date:
        return f"It's {clock} on {day}, sir."
    if is_time:
        return f"It's {clock}, sir."
    return f"It's {day}, sir."


def _is_dispatch(text: str) -> bool:
    t = text.strip().lower()
    return any(t.startswith(pre) for pre in _DISPATCH_PREFIXES)


def _websearch_query(text: str) -> str | None:
    """Return the search query if `text` is an EXPLICIT web-search request, else
    None. Explicit-trigger only — there is no implicit escalation. File searches
    ('search for files about X') own their phrasing and are never web searches."""
    t = text.strip().lower()
    if any(t.startswith(p) for p in _FILE_SEARCH_PREFIXES):
        return None                              # the file-search lane owns these
    for pre in _WEBSEARCH_PREFIXES:              # longest-first
        if t == pre or t.startswith(pre + " "):
            q = text.strip()[len(pre):].strip(" ,.?")
            return q or None
    return None


def _ai_provider_request(text: str) -> tuple[str, str] | None:
    """Return (provider, query) if text is 'ask gemini/grok ...', else None."""
    t = text.strip().lower()
    for pre, provider in _AI_PROVIDER_PREFIXES.items():
        if t.startswith(pre):
            return provider, text.strip()[len(pre):].strip(" ,.?")
    return None


# Account / credential requests Jarvis genuinely can't do. These must be answered
# HONESTLY here (a capability Jarvis lacks) — never leaked to a search/cloud lane
# that would chatbot at them ("use account neocloup.999" -> Gemini was the bug).
_ACCOUNT_RE = re.compile(
    r"^(?:use\s+account\b|use\s+the\s+account\b|switch\s+account\b|"
    r"switch\s+to\s+account\b|sign\s*in\b|sign\s*into\b|log\s*in\b|"
    r"log\s*into\b|login\b|use\s+my\s+\w+\s+account\b)", re.I)


def _account_request(text: str) -> str | None:
    """Honest reply for account/sign-in requests (a capability Jarvis lacks)."""
    t = _WAKE_RE.sub("", text.strip()).strip()
    if _ACCOUNT_RE.match(t):
        return ("I can't sign into accounts or use credentials, sir — that's not "
                "something I'm able to do. Tell me what to do once you're signed "
                "in and I'll take it from there.")
    return None


def _do_websearch(query: str) -> str:
    """Run the GATED web-search tool (rule #6 — explicit opt-in only here)."""
    if not query:
        return "What would you like me to search for, sir?"
    try:
        return registry.run("web_search", query, allow_gated=True)
    except registry.ToolError as e:
        return f"I couldn't search just now, sir. ({e})"


# Information lane: weather + news. Both are GATED tools (network); these
# explicit triggers are the only voice path that opts them in (allow_gated=True),
# mirroring web_search above.
_WEATHER_TRIGGERS = ("what's the weather", "what is the weather", "whats the weather",
                     "how's the weather", "hows the weather", "the weather",
                     "what's the forecast", "what is the forecast", "the forecast",
                     "weather forecast", "weather in", "weather for",
                     "weather today", "weather tomorrow")
_NEWS_TRIGGERS = ("what's the news", "what is the news", "whats the news",
                  "the news", "news about", "news on", "any news", "latest news",
                  "headlines", "give me the news", "catch me up on the news")
_TAIL_FILLER = re.compile(r"\s+(today|tomorrow|right now|now|please|currently)$", re.I)


def _weather_query(text: str) -> str | None:
    """Return a location ('' = default/WEATHER_LOCATION) if `text` asks for
    weather, else None."""
    t = text.strip().rstrip(".!?")
    if not any(p in t.lower() for p in _WEATHER_TRIGGERS):
        return None
    m = re.search(r"\b(?:in|for)\s+(.+)$", t, re.I)
    loc = m.group(1).strip() if m else ""
    return _TAIL_FILLER.sub("", loc).strip()


def _news_query(text: str) -> str | None:
    """Return a topic ('' = default/NEWS_TOPICS) if `text` asks for news, else None."""
    t = text.strip().rstrip(".!?")
    if not any(p in t.lower() for p in _NEWS_TRIGGERS):
        return None
    m = re.search(r"\b(?:about|on|regarding)\s+(.+)$", t, re.I)
    topic = m.group(1).strip() if m else ""
    return _TAIL_FILLER.sub("", topic).strip()


def _do_weather(location: str) -> str:
    try:
        return registry.run("weather", location, allow_gated=True)
    except registry.ToolError as e:
        return f"I couldn't get the weather just now, sir. ({e})"


def _do_news(topic: str) -> str:
    try:
        return registry.run("news", topic, allow_gated=True)
    except registry.ToolError as e:
        return f"I couldn't pull the news just now, sir. ({e})"


def _file_op(text: str) -> tuple[str, str] | None:
    """Return (op, arg) if text matches a file trigger, else None.
    op is one of: search, open, summarize. Service words ("open my email")
    are NOT files — they fall through to the email/calendar/desktop intents."""
    t = text.strip().lower()
    for pre in _FILE_SEARCH_PREFIXES:
        if t.startswith(pre):
            return "search", text.strip()[len(pre):].strip(" ,.?")
    for pre in _FILE_OPEN_PREFIXES:
        if t.startswith(pre):
            arg = text.strip()[len(pre):].strip(" ,.?")
            first = arg.lower().split()[0] if arg else ""
            if arg.lower() in _NOT_FILES or first in _NOT_FILES:
                return None
            return "open", arg
    for pre in _FILE_SUMMARIZE_PREFIXES:
        if t.startswith(pre):
            return "summarize", text.strip()[len(pre):].strip(" ,.?")
    return None


def _handoff_project(text: str) -> str | None:
    """Return project name if text is a 'work on my X project' request, else None."""
    t = text.strip().lower()
    for pre in _HANDOFF_PREFIXES:
        if t.startswith(pre):
            return text.strip()[len(pre):].strip(" ,.?")
    return None


def _do_handoff(project_name: str, on_done) -> str:
    """Find a project folder and dispatch a Claude Code job against it."""
    if not project_name:
        return "Which project, sir?"
    from pathlib import Path
    from tools.files import _SEARCH_ROOTS
    from security.paths import assert_safe_workdir
    # Find the first directory whose name contains the project name. Use
    # removesuffix, NOT rstrip — rstrip(" project") strips a CHARACTER SET, so
    # "scraper" would become "scra" and never match its folder.
    pn = project_name.lower().strip()
    pn = pn.removesuffix(" project").strip() or pn
    found_dir = None
    for root in _SEARCH_ROOTS:
        for p in root.iterdir() if root.exists() else []:
            if p.is_dir() and pn in p.name.lower():
                found_dir = p
                break
        if found_dir:
            break
    if not found_dir:
        return f"I couldn't find a project folder matching {project_name!r}, sir."
    try:
        assert_safe_workdir(str(found_dir))
    except PermissionError:
        return "That project is inside my own folder, sir. I won't dispatch there."

    def _fire(found=found_dir) -> str:
        from agents import config as agent_config
        original = agent_config.CLAUDE_WORKDIR
        agent_config.CLAUDE_WORKDIR = str(found)
        try:
            return agent_dispatch.dispatch(
                "Review and improve the project in the current directory.",
                on_done)
        finally:
            agent_config.CLAUDE_WORKDIR = original

    # Spends agent budget on a real Claude job -> confirm gate.
    from tools import confirm
    return confirm.stage(
        f"Dispatching a Claude agent on {found_dir.name} (uses budget)", _fire)


def _do_file_op(op: str, arg: str) -> str:
    if not arg:
        return "What file, sir?"
    try:
        if op == "search":
            return registry.run("file_search", arg)
        if op == "open":
            return registry.run("file_open", arg)
        if op == "summarize":
            return registry.run("file_summarize", arg)
    except PermissionError:
        # Rule #8: the security layer raises PermissionError for any path inside
        # the protected Jarvis folder. Refuse cleanly instead of crashing the loop.
        return ("That's inside my own project folder, sir. I can't touch those "
                "files — that's a hard rule.")
    except registry.ToolError as e:
        return f"I had trouble with that file, sir. ({e})"
    return "I'm not sure what to do with that file, sir."


def _do_ai_search(provider: str, query: str) -> str:
    """Run the GATED ai_search tool against a specific provider (explicit opt-in)."""
    if not query:
        return f"What would you like me to ask {provider}, sir?"
    try:
        return registry.run("ai_search", query, provider=provider, allow_gated=True)
    except registry.ToolError as e:
        return f"I couldn't reach {provider} just now, sir. ({e})"


def _strip_prefix(text: str, prefixes) -> str | None:
    """Return the remainder after the first matching prefix, else None.
    WORD-BOUNDARY match only — 'studying' must not match the prefix 'study'
    (that once turned 'tasks are done' into a paid Claude task 's are done')."""
    t = text.strip().lower()
    for pre in prefixes:
        if t == pre:
            return ""
        if t.startswith(pre + " ") or t.startswith(pre + ","):
            return text.strip()[len(pre):].strip(" ,.?")
    return None


def _dispatch_prompt(text: str) -> str:
    """Strip a leading 'Claude,' address so what's left is the actual task."""
    t = text.strip()
    low = t.lower()
    for pre in _DISPATCH_PREFIXES:
        if low.startswith(pre):
            return t[len(pre):].strip(" ,")
    return t


# "use/ask/send/hand ... to Claude [task]" — a hand-off the user asks for
# explicitly (distinct from the immediate "Claude, <task>" address). These are
# CONFIRM-GATED: dispatch spends the agent budget, so Jarvis asks "shall I
# proceed?" first (Neil's preference). "use Claude" with no task -> ask what.
_CLAUDE_HANDOFF_RE = re.compile(
    r"^(?:please\s+)?(?:can you\s+|could you\s+|go ahead and\s+)?"
    r"(?:use|ask|send(?:\s+(?:this|it|that))?\s+to|hand(?:\s+(?:this|it|that))?"
    r"\s+(?:to|over to)|give(?:\s+(?:this|it|that))?\s+to)\s+claude\b"
    r"[,:]?\s*(?:to\s+|and\s+)?(?P<task>.*)$", re.I)


def _claude_handoff(text: str) -> str | None:
    """Return the task to hand to Claude (possibly '' = ask which), or None if
    this utterance isn't a Claude hand-off request."""
    m = _CLAUDE_HANDOFF_RE.match(text.strip().rstrip(".!?"))
    if not m:
        return None
    return m.group("task").strip()


def _turn_error_reply(e: Exception) -> str:
    """Speakable message for an unexpected error during a turn. The session must
    NEVER die because one reply path failed (a dead Ollama took the whole stack
    down once) — log the traceback, apologize, keep listening."""
    traceback.print_exc()
    if isinstance(e, ConnectionError):
        return ("I can't reach my local brain, sir. Make sure Ollama is "
                "running, then ask me again.")
    return f"Something went wrong with that one, sir. ({type(e).__name__})"


# Barge-in: interrupt Jarvis by talking over it. The wake recorder is muted
# during TTS (rule #5), but the SEPARATE mic-level stream (audio_level.py)
# still hears the room — sustained voice above the threshold fires STOP, which
# every TTS playback loop polls. Tune/disable in .env:
#   JARVIS_BARGE_IN=on|off   JARVIS_BARGE_THRESH=0.55   JARVIS_BARGE_HOLD=0.4
_BARGE_IN = os.getenv("JARVIS_BARGE_IN", "on").strip().lower() in (
    "on", "1", "true", "yes")
# Threshold: ADAPTIVE by default. Real speech at desk distance lands ~0.15-0.35
# on the monitor's scale — the old fixed 0.45 was physically unreachable (root
# cause of "I can't cut it out"). Each utterance we sample the room baseline
# (speaker bleed included) for 0.5s, then trigger on a clear rise above it.
# Set JARVIS_BARGE_THRESH for a fixed absolute override.
_BARGE_THRESH_ENV = os.getenv("JARVIS_BARGE_THRESH", "").strip()
_BARGE_HOLD_S = float(os.getenv("JARVIS_BARGE_HOLD", "0.25"))
_BARGE_DEBUG = os.getenv("JARVIS_BARGE_DEBUG", "").strip() == "1"
_mic_monitor = None                  # set by _start_mic_publisher
_pending_learn: str | None = None    # ask-and-learn: phrase awaiting a lesson


def _start_barge_watch():
    """Watch the room while TTS plays; STOP on sustained voice. Returns a
    stop-event for the watcher (None if barge-in is unavailable)."""
    if not _BARGE_IN or _mic_monitor is None:
        return None
    done = threading.Event()

    def _watch():
        # Calibrate against THIS utterance's baseline (room + speaker bleed).
        samples = []
        t0 = time.time()
        while time.time() - t0 < 0.5 and not done.is_set():
            try:
                samples.append(_mic_monitor.level() or 0.0)
            except Exception:
                return
            time.sleep(0.05)
        base = sorted(samples)[len(samples) // 2] if samples else 0.05
        # If the user is ALREADY talking during calibration, the baseline is
        # their voice and the trigger would float out of reach — cap it.
        base = min(base, 0.25)
        if _BARGE_THRESH_ENV:
            trigger = float(_BARGE_THRESH_ENV)
        else:
            trigger = max(base * 2.5, base + 0.12, 0.15)
        if _BARGE_DEBUG:
            print(f"[barge-in] baseline {base:.2f} -> trigger {trigger:.2f}")
        hot, peak = 0.0, 0.0
        while not done.is_set():
            try:
                lvl = _mic_monitor.level() or 0.0
            except Exception:
                return
            peak = max(peak, lvl)
            hot = hot + 0.05 if lvl >= trigger else 0.0
            if hot >= _BARGE_HOLD_S:
                print("[barge-in] voice detected — interrupting")
                state_bus.event("barge-in interrupt")
                STOP.set()
                return
            time.sleep(0.05)
        if _BARGE_DEBUG:
            print(f"[barge-in] peak this utterance: {peak:.2f} "
                  f"(trigger {trigger:.2f})")

    threading.Thread(target=_watch, daemon=True, name="barge-in").start()
    return done


def _say(speak, recorder, text: str) -> None:
    """Speak with the mic muted (rule #5), serialized against other speech.
    Every spoken reply passes through here, so this is also where the output
    filter lives: meta-talk/tool-JSON is stripped before TTS (and before the
    HUD shows the text)."""
    from brain import sanitize
    raw_len = len(text or "")
    text = sanitize.clean_for_speech(text)
    with _speak_lock:
        state_bus.publish(state_bus.SPEAKING, jarvis_text=text)
        recorder.set_microphone(False)
        barge = _start_barge_watch()
        _sw = dtrace.stopwatch()
        try:
            speak(text)
        finally:
            if barge is not None:
                barge.set()
            recorder.set_microphone(True)
            # H12: a reply cut off mid-sentence by barge-in was previously
            # logged identically to one spoken in full. STOP is what every TTS
            # playback loop polls, so it is also the interruption signal.
            dtrace.record(
                "tts", backend=os.getenv("JARVIS_TTS_BACKEND", "edge"),
                voice=os.getenv("JARVIS_TTS_VOICE", "en-GB-RyanNeural"),
                chars=len(text or ""), sanitized=(len(text or "") != raw_len),
                interrupted=STOP.is_set(), ms=_sw(),
                because=("interrupted by barge-in (STOP set during playback)"
                         if STOP.is_set() else "spoken in full"))


# Which intent matcher produced each routing variable, and the lane it implies.
# The variables are all computed EAGERLY in run() before the dispatch chain
# picks a winner, so "which matchers were considered" costs a dict snapshot
# rather than the 30-branch refactor it would need if each kept its own `if`.
# (variable-in-run(), matcher that produced it, lane label)
_ROUTE_TABLE = (
    ("datetime_reply", "_datetime_reply", "time"),
    ("task_text", "_strip_prefix/_TASK_PREFIXES", "task"),
    ("screen_ctl", "_screen_control_intent", "screen"),
    ("is_screen_capture", "_SCREEN_CAPTURE_PREFIXES", "screen"),
    ("is_screen_describe", "_SCREEN_DESCRIBE_PREFIXES", "screen"),
    ("note_req", "_note_intent", "notes"),
    ("task_req", "_task_intent", "tasks"),
    ("weather_req", "_weather_query", "weather"),
    ("news_req", "_news_query", "news"),
    ("desktop_req", "_desktop_intent", "desktop"),
    ("search_query", "_websearch_query", "search"),
    ("ai_req", "_ai_provider_request", "search"),
    ("file_req", "_file_op", "files"),
    ("is_email", "_EMAIL_TRIGGERS", "email"),
    ("is_email_send", "_EMAIL_SEND_TRIGGERS", "email"),
    ("is_calendar", "_CALENDAR_TRIGGERS", "calendar"),
    ("is_briefing", "_BRIEFING_TRIGGERS", "briefing"),
    ("learn_topic", "_LEARN_PREFIXES", "learning"),
    ("know_topic", "_KNOW_PREFIXES", "learning"),
    ("planner_goal", "_planner_goal", "plan"),
    ("handoff_project", "_handoff_project", "handoff"),
    ("claude_handoff", "_claude_handoff", "handoff"),
    ("account_req", "_account_request", "account"),
    ("type_req", "_TYPE_RE", "inject"),
    ("is_inbox", "_INBOX_TRIGGERS", "inbox"),
    ("is_index_refresh", "_INDEX_REFRESH_TRIGGERS", "index"),
    ("is_tab_close", "_TAB_CLOSE_TRIGGERS", "desktop"),
    ("is_browser_close", "_BROWSER_CLOSE_TRIGGERS", "desktop"),
    ("is_jobstatus", "_JOBSTATUS_TRIGGERS", "dispatch"),
    ("is_day_summary", "_DAY_SUMMARY_TRIGGERS", "summary"),
    ("routine_reply", "routines.handle", "routine"),
)


def _resolved_stt_model(recorder) -> str | None:
    """The Whisper model the recorder ACTUALLY loaded, if it will tell us.

    voice/stt.py walks a fallback ladder [requested, medium.en, small.en] so an
    unknown model or a failed download can't kill boot — but it prints the
    outcome once and correlates it to nothing. Recording the real value beside
    the requested one is what makes a silent downgrade visible per turn."""
    for attr in ("model", "main_model_type", "model_type"):
        try:
            val = getattr(recorder, attr, None)
            if isinstance(val, str) and val:
                return val
        except Exception:
            continue
    return None


def _fired(value) -> bool:
    """Did this matcher produce a result? Bools are truthy-tested; everything
    else (match objects, tuples, strings) is None-tested, mirroring how the
    dispatch chain itself checks them."""
    return bool(value) if isinstance(value, bool) else value is not None


def _record_route(lane: str, loc: dict) -> str:
    """Record the routing decision and return the human reason string (H4).

    `loc` is run()'s locals() at the point every matcher has been evaluated.
    Returns the reason so the SAME string can populate smartlane.jsonl's
    `route_reason`, a field whose name has always promised a reason and which
    was previously handed the lane label.
    """
    winner, considered = None, []
    try:
        for var, matcher, implied in _ROUTE_TABLE:
            if var not in loc:
                continue
            if _fired(loc[var]):
                considered.append(matcher)
                if winner is None and implied == lane:
                    winner = matcher
        brain_lane = loc.get("brain_lane")
        if winner is None and brain_lane:
            # agent / chat / rag are not keyword matchers — they are the
            # fallthrough, which is itself the decision worth recording.
            winner = f"fallthrough:{brain_lane}"
        reason = (f"{winner or 'unmatched'} -> lane={lane}"
                  + (f"; also fired: {', '.join(m for m in considered if m != winner)}"
                     if len(considered) > 1 else "")
                  + ("" if considered else "; no keyword matcher fired"))
        dtrace.record("route", lane=lane, matcher=winner,
                      considered=considered, because=reason)
        return reason
    except Exception:
        return lane


def _trace_turn(user_text: str, lane: str, reply: str,
                route_reason: str | None = None) -> None:
    """Append one fail-soft, non-blocking trace record for this turn (data
    collection only -> vault/traces/smartlane.jsonl, gitignored). Reads the
    turn's tool calls from the registry trace buffer; outcome is derived from the
    real tool results, not the reply wording. Never raises into the turn.

    `route_reason` now carries the actual matcher that fired (see _record_route);
    it falls back to the lane label only when the reason is unavailable."""
    try:
        from dispatch import trace
        try:
            from dispatch.model_config import MODEL_ID as _model
        except Exception:
            _model = "unknown"
        calls = registry.stop_trace()
        trace.append_turn(heard=user_text, lane=lane,
                          route_reason=route_reason or lane,
                          model=_model, tool_calls=calls,
                          spoken_reply=reply)
        # Close the decision-trace row for this turn. outcome is derived from the
        # REAL tool results (trace.outcome_of), never the reply wording.
        dtrace.record("reply", text=reply, outcome=trace.outcome_of(calls))
        dtrace.finish(lane=lane, outcome=trace.outcome_of(calls))
    except Exception as e:
        print(f"[trace] WARNING: {type(e).__name__}: {e}")


def _make_on_done(speak, recorder):
    """Build the job-completion callback: desktop/phone notify + spoken status."""
    def on_done(result: agent_dispatch.JobResult) -> None:
        title = "Jarvis — job done" if result.ok else "Jarvis — job failed"
        notify.send(title, (result.detail or result.summary)[:400])
        _say(speak, recorder, result.summary)
    return on_done


def _start_mic_publisher(recorder) -> None:
    """
    Background daemon: while LISTENING, sample the real mic level and publish it
    for the HUD (SIGNAL gauge / sphere pulse / radar). Best-effort and isolated —
    if no live level source is available it simply publishes nothing. Never
    touches the voice pipeline.
    """
    global _mic_monitor
    try:
        from voice.audio_level import MicLevelMonitor
        monitor = MicLevelMonitor(recorder)
        monitor.start()
        if not monitor.available():
            print("[barge-in] UNAVAILABLE — no second mic stream; talking "
                  "over Jarvis won't interrupt (F5 still cuts speech).")
            return                              # cosmetic fallback; nothing to do
        _mic_monitor = monitor                  # shared with barge-in watcher

        def _pump():
            while True:
                try:
                    if state_bus.current_state() == state_bus.LISTENING:
                        lvl = monitor.level()
                        if lvl is not None:
                            state_bus.set_mic_level(lvl)
                except Exception:
                    pass
                time.sleep(0.05)

        threading.Thread(target=_pump, daemon=True, name="mic-level").start()
        thresh_desc = (_BARGE_THRESH_ENV or "adaptive")
        print(f"[barge-in] armed — talk over me to interrupt "
              f"(thresh {thresh_desc}, hold {_BARGE_HOLD_S}s)"
              if _BARGE_IN else "[barge-in] disabled (JARVIS_BARGE_IN=off)")
    except Exception as e:
        print(f"[loop] mic-level publisher disabled (non-fatal): {e}")
        print("[barge-in] UNAVAILABLE — the second mic stream didn't open, "
              "so talking over Jarvis won't interrupt. F5 still cuts speech.")


def _print_brain_banner() -> None:
    """Surface the ACTUAL resolved brain model + thinking/lane state at startup,
    so it's visible in the terminal which model is running (vs. the stale default
    in the protected llm.py) and whether reasoning is on."""
    try:
        from brain import llm
        from dispatch.model_config import MAIN_BRAIN
        thinking = "ON" if MAIN_BRAIN.default_thinking else "OFF (/no_think)"
        smart = os.getenv("JARVIS_SMART_LANE", "grok").strip().lower()
        smart_desc = "LOCAL-ONLY (off)" if smart in ("off", "0", "no", "false") \
            else f"cloud={smart}"
        print(f"[brain] model={llm.MODEL}  thinking={thinking}  "
              f"smart-lane={smart_desc}")
    except Exception as e:
        print(f"[brain] (could not read model config: {type(e).__name__}: {e})")


def run(recorder, speak, wake_word: str = "Hey Jarvis") -> None:
    _print_brain_banner()
    print(f'Ready. Say "{wake_word}" then talk. Ctrl+C to quit.')
    on_done = _make_on_done(speak, recorder)
    # Phase 7: proactive daily briefing (JARVIS_BRIEFING_TIME in .env; off if unset).
    try:
        from copilot import briefing as copilot_briefing
        copilot_briefing.start_scheduler(lambda text: _say(speak, recorder, text))
    except Exception as e:
        print(f"[copilot] scheduler unavailable (non-fatal): {e}")
    # model/phase left empty here so the voice process never shells out for stats;
    # the overlay fills them from ui/sysstats.py (its own process).
    state_bus.publish(state_bus.IDLE)
    _start_mic_publisher(recorder)
    while True:
        STOP.clear()
        state_bus.publish(state_bus.LISTENING, mic_level=0.0)
        try:
            user_text = recorder.text()      # blocks until wake word + speech
        except (BrokenPipeError, EOFError, OSError) as e:
            # RealtimeSTT's transcription subprocess died (common on Windows when
            # the child process loses its IPC pipe). Log and keep the outer loop
            # alive — the next recorder.text() call will either reconnect or
            # surface a clean error rather than taking down the whole session.
            print(f"[loop] recorder pipe error (non-fatal): {e}")
            continue
        if not user_text:
            continue
        state_bus.event(f"wake + transcribed: {user_text[:40]}")

        # Inner loop: one turn + follow-up chain (no wake word needed). Exits when
        # the follow-up window times out (user_text = None) or STOP fires.
        # prev_turn_id chains follow-ups to the turn they answer, so the
        # conversation graph is reconstructible (a follow-up turn is
        # conversationally dependent but was previously indistinguishable).
        prev_turn_id = None
        while user_text and not STOP.is_set():
            print(f"You: {user_text}")
            # Show the captured utterance and switch the orb to "processing".
            state_bus.publish(state_bus.THINKING, user_text=user_text, jarvis_text="")
            registry.start_trace()        # record this turn's tool calls (data only)
            # --- decision trace: open the turn (H1/H2) --------------------
            is_followup = prev_turn_id is not None
            prev_turn_id = dtrace.begin(followup_of=prev_turn_id)
            dtrace.record(
                "stt", raw=user_text, chars=len(user_text or ""),
                followup=is_followup,
                because=("follow-up window capture (no wake word required)"
                         if is_followup else
                         "wake word + transcription via RealtimeSTT"))
            dtrace.set_config(stt_model=_resolved_stt_model(recorder))

            # --- special commands (no LLM call — rule #1) ---
            # Order: dispatch + reload (explicit), then routines (deterministic,
            # taught rules), then the LLM as the fallback. routines.handle returns
            # None when the utterance isn't a routine, so normal turns fall through.
            try:
                # Confirm gate: a staged risky action intercepts the very next
                # utterance (yes -> run, no -> cancel, unrelated -> dropped).
                from tools import confirm
                if confirm.pending():
                    resolved = confirm.resolve(user_text)
                    if resolved is not None:
                        print(f"Jarvis: {resolved}")
                        state_bus.event("confirm-gate resolved")
                        # This turn short-circuits the whole matcher chain, so
                        # record that as the routing decision rather than
                        # leaving the stage null.
                        dtrace.record(
                            "route", lane="confirm", matcher="confirm.pending",
                            considered=[],
                            because="a staged action was pending; the gate "
                                    "intercepts the next utterance before any "
                                    "matcher runs")
                        _trace_turn(user_text, "confirm", resolved,
                                    "confirm.pending -> lane=confirm")
                        _say(speak, recorder, resolved)
                        if STOP.is_set():
                            break
                        state_bus.publish(state_bus.LISTENING)
                        user_text = listen_for_followup(recorder, FOLLOW_UP_TIMEOUT)
                        continue
                # ROOT-CAUSE FIX (2026-06-12): when the STT text still carries
                # the wake phrase ("Hey Jarvis, do this, ..."), every
                # startswith-based trigger below silently missed and the turn
                # fell to the agent — the planner lane NEVER fired by voice.
                # All routing matches on route_text (wake phrase stripped);
                # journaling/memory keep the original user_text.
                route_text = _WAKE_RE.sub("", user_text.strip())
                # Post-STT normalization stage (H3). IDENTITY in Phase 0 — it
                # changes nothing; it reports what each of the four wake-strippers
                # WOULD do so their disagreement is visible per turn instead of
                # being folded into four silent behaviours. Phase 1 consolidates
                # them for real.
                _nsw = dtrace.stopwatch()
                _, _nrules, _nreport = normalize.normalize(user_text)
                dtrace.record("normalize", text=route_text, rules=_nrules,
                              wake=_nreport, identity=True, ms=_nsw(),
                              because=normalize.because(_nreport))
                t_low = route_text.strip().lower()
                brain_lane = None          # set when the LLM/agent answers
                ai_req = _ai_provider_request(route_text)
                search_query = _websearch_query(route_text)
                file_req = _file_op(route_text)
                handoff_project = _handoff_project(route_text)
                is_inbox = any(t in t_low for t in _INBOX_TRIGGERS)
                is_index_refresh = any(t in t_low for t in _INDEX_REFRESH_TRIGGERS)
                is_screen_capture = any(t_low.startswith(t) for t in _SCREEN_CAPTURE_PREFIXES)
                # describe triggers match ANYWHERE: "can you look at my screen"
                # must hit this lane, not fall to the agent (2026-06-12).
                is_screen_describe = any(t in t_low for t in _SCREEN_DESCRIBE_PREFIXES)
                screen_ctl = _screen_control_intent(route_text)
                note_req = _note_intent(route_text)
                task_req = _task_intent(route_text)
                weather_req = _weather_query(route_text)
                news_req = _news_query(route_text)
                datetime_reply = _datetime_reply(route_text)
                learn_topic = _strip_prefix(route_text, _LEARN_PREFIXES)
                know_topic = _strip_prefix(route_text, _KNOW_PREFIXES)
                is_learn_progress = any(t in t_low for t in _LEARN_PROGRESS_TRIGGERS)
                is_learn_resume = any(t in t_low for t in _LEARN_RESUME_TRIGGERS)
                is_learn_pause = any(t in t_low for t in _LEARN_PAUSE_TRIGGERS)
                is_briefing = any(t in t_low for t in _BRIEFING_TRIGGERS)
                is_day_summary = any(t in t_low for t in _DAY_SUMMARY_TRIGGERS)
                is_jobstatus = any(t in t_low for t in _JOBSTATUS_TRIGGERS)
                is_calendar = any(t in t_low for t in _CALENDAR_TRIGGERS)
                is_email = any(t in t_low for t in _EMAIL_TRIGGERS)
                is_email_send = any(t in t_low for t in _EMAIL_SEND_TRIGGERS)
                if is_calendar or is_email or is_email_send:
                    file_req = None       # service words are never file ops
                type_req = _TYPE_RE.match(route_text.strip().rstrip(".!?"))
                task_text = _strip_prefix(route_text, _TASK_PREFIXES)
                # MONEY GUARD: status questions must never become paid tasks
                # ("task status" / "task board" stripped to "status"/"board").
                if task_text is not None and (
                        any(t in t_low for t in _JOBSTATUS_TRIGGERS)
                        or task_text in ("", "status", "board", "list")):
                    task_text = None
                planner_goal = _planner_goal(route_text)
                is_tab_close = any(t_low.startswith(t) or t == t_low
                                   for t in _TAB_CLOSE_TRIGGERS)
                is_browser_close = any(t in t_low
                                       for t in _BROWSER_CLOSE_TRIGGERS)
                desktop_req = _desktop_intent(route_text)
                account_req = _account_request(route_text)
                claude_handoff = _claude_handoff(route_text)
                is_special = (_is_dispatch(route_text) or _is_reload(route_text)
                              or claude_handoff is not None
                              or account_req is not None
                              or ai_req is not None or search_query is not None
                              or file_req is not None or handoff_project is not None
                              or is_inbox or is_index_refresh
                              or is_screen_capture or is_screen_describe
                              or screen_ctl is not None or note_req is not None
                              or task_req is not None
                              or weather_req is not None or news_req is not None
                              or datetime_reply is not None
                              or learn_topic is not None or know_topic is not None
                              or is_learn_progress or is_learn_resume
                              or is_learn_pause or is_briefing or is_day_summary
                              or is_jobstatus
                              or is_calendar or is_email or is_email_send
                              or type_req is not None or task_text is not None
                              or is_tab_close or is_browser_close
                              or planner_goal is not None
                              or desktop_req is not None)
                routine_reply = None if is_special else routines.handle(user_text)
                if datetime_reply is not None:
                    reply = datetime_reply
                elif account_req is not None:
                    # Capability Jarvis lacks — answer honestly, never search/cloud.
                    reply = account_req
                elif is_briefing:
                    from copilot import briefing as copilot_briefing
                    state_bus.event("briefing requested")
                    reply = copilot_briefing.briefing()
                elif is_day_summary:
                    from brain import thoughts
                    reply = thoughts.summarize_today()
                elif planner_goal is not None:
                    from brain import planner
                    state_bus.event(f"plan: {planner_goal[:30]}")
                    reply = planner.plan_and_execute(planner_goal)
                elif task_text is not None:
                    from agents import taskboard
                    state_bus.event(f"task: {task_text[:30]}")
                    reply = taskboard.submit(
                        task_text, lambda t: _say(speak, recorder, t))
                elif is_tab_close:
                    try:
                        reply = registry.run("tab_close")
                    except registry.ToolError as e:
                        reply = f"I couldn't close the tab, sir. ({e})"
                elif is_browser_close:
                    from tools import confirm
                    reply = confirm.stage(
                        "Closing the whole browser",
                        lambda: registry.run("window_close", "chrome"))
                elif type_req is not None:
                    txt, win = type_req.group("text"), type_req.group("win")
                    state_bus.event(f"inject: type into {win[:20]}")
                    try:
                        reply = registry.run("inject_type", win, txt)
                    except registry.ToolError as e:
                        reply = f"I couldn't type there, sir. ({e})"
                elif is_email_send:
                    # Sending stays read-only API-wise; act like Neil instead:
                    # open a Gmail compose window ready to type.
                    registry.run("browser_tab",
                                 "https://mail.google.com/mail/u/0/?fs=1&tf=cm")
                    reply = "Compose window open, sir — ready when you are."
                elif is_calendar:
                    from copilot import google_workspace as gw
                    if gw.connected():
                        # Gated calendar tool (explicit trigger -> allow_gated).
                        reply = registry.run("calendar_brief", allow_gated=True)
                    else:
                        # Neil's preference: no API connected -> act like him
                        # and just open it in the browser.
                        registry.run("browser_tab", "https://calendar.google.com")
                        reply = "Google isn't linked yet, sir — opening your calendar in a tab instead."
                elif is_email:
                    from copilot import google_workspace as gw
                    if gw.connected():
                        # Gated triage tool: summarise + flag priority mail.
                        reply = registry.run("email_triage", allow_gated=True)
                    else:
                        registry.run("browser_tab", "https://mail.google.com")
                        reply = "Google isn't linked yet, sir — opening Gmail in a tab instead."
                elif is_jobstatus:
                    from agents import taskboard
                    parts = [taskboard.board_text(), agent_dispatch.status_text()]
                    try:
                        from learning import store as topic_store
                        if topic_store.list_topics():
                            from learning import researcher
                            parts.append(researcher.progress_report())
                    except Exception:
                        pass
                    reply = " ".join(parts)
                elif is_learn_pause:
                    from learning import researcher
                    researcher.pause_all()
                    reply = "Pausing my studies, sir. Say resume learning to continue."
                elif is_learn_resume:
                    from learning import researcher
                    reply = researcher.resume_any()
                elif is_learn_progress:
                    from learning import researcher
                    reply = researcher.progress_report()
                elif know_topic is not None:
                    from learning import researcher
                    reply = researcher.knows(know_topic)
                elif learn_topic is not None:
                    from learning import researcher
                    state_bus.event(f"learning: {learn_topic[:30]}")
                    reply = researcher.start(learn_topic)
                elif claude_handoff is not None:
                    # "use/ask/send/hand ... to Claude [task]" — confirm-gated so
                    # it never spends the agent budget without a yes.
                    if not claude_handoff:
                        reply = "What should I hand to Claude, sir?"
                    elif not agent_dispatch.budget.can_dispatch():
                        reply = ("I'm out of today's Claude budget, sir — that "
                                 "hand-off would exceed the cap.")
                    else:
                        from tools import confirm
                        _task = claude_handoff
                        reply = confirm.stage(
                            f"sending “{_task[:50]}” to Claude",
                            lambda t=_task: agent_dispatch.dispatch(t, on_done))
                elif _is_dispatch(route_text):
                    state_bus.event("dispatch: Claude job")
                    state_bus.publish(objective={"label": "DISPATCH ACTIVE", "pct": 50})
                    reply = agent_dispatch.dispatch(_dispatch_prompt(route_text), on_done)
                elif _is_reload(route_text):
                    reply = llm.reload_journal()
                elif ai_req is not None:
                    reply = _do_ai_search(*ai_req)
                elif search_query is not None:
                    reply = _do_websearch(search_query)
                elif handoff_project is not None:
                    reply = _do_handoff(handoff_project, on_done)
                elif is_inbox:
                    reply = registry.run("inbox_read")
                elif is_index_refresh:
                    reply = registry.run("index_refresh")
                elif file_req is not None:
                    reply = _do_file_op(*file_req)
                elif desktop_req is not None:
                    tool, arg = desktop_req
                    state_bus.event(f"desktop: {tool} {arg[:24]}")
                    try:
                        if tool == "window_close":
                            # Risky (can lose unsaved work) -> confirm gate.
                            from tools import confirm
                            reply = confirm.stage(
                                f"Closing the {arg} window",
                                lambda a=arg: registry.run("window_close", a))
                        else:
                            reply = (registry.run(tool) if not arg
                                     else registry.run(tool, arg))
                    except registry.ToolError as e:
                        reply = f"I couldn't do that, sir. ({e})"
                elif is_screen_describe:
                    reply = registry.run("screen_describe")
                elif is_screen_capture:
                    reply = registry.run("screen_capture")
                elif screen_ctl is not None:
                    sc_tool, sc_arg = screen_ctl
                    state_bus.event(f"screen: {sc_tool} {sc_arg[:24]}")
                    try:
                        reply = registry.run(sc_tool, sc_arg)
                    except registry.ToolError as e:
                        reply = f"I couldn't do that on screen, sir. ({e})"
                elif note_req is not None:
                    n_tool, n_arg = note_req
                    try:
                        reply = (registry.run(n_tool, n_arg) if n_arg
                                 else registry.run(n_tool))
                    except registry.ToolError as e:
                        reply = f"I couldn't manage that note, sir. ({e})"
                elif task_req is not None:
                    tk_tool, tk_arg = task_req
                    try:
                        reply = (registry.run(tk_tool, tk_arg) if tk_arg
                                 else registry.run(tk_tool))
                    except registry.ToolError as e:
                        reply = f"I couldn't manage that task, sir. ({e})"
                elif weather_req is not None:
                    reply = _do_weather(weather_req)
                elif news_req is not None:
                    reply = _do_news(news_req)
                elif routine_reply is not None:
                    reply = routine_reply
                else:
                    # Phase 6 RAG: a question that names a learned topic is
                    # answered from that topic's local knowledge store.
                    rag_topic = None
                    try:
                        from learning import store as topic_store
                        rag_topic = topic_store.find_topic(user_text)
                        if rag_topic and not (topic_store.load_meta(rag_topic)
                                              or {}).get("n_chunks"):
                            rag_topic = None
                    except Exception:
                        rag_topic = None
                    if rag_topic:
                        from learning import researcher
                        brain_lane = "rag"
                        reply = researcher.answer(rag_topic, user_text)
                    elif _AGENT_TOOLS:
                        brain_lane = "agent"
                        # Brain Routing v2: the local model gets the safe tool
                        # registry — it acts on natural phrasing the keyword
                        # fast-path above didn't catch, or just chats.
                        # feat/brain-dispatch: route the brain-lane turn through
                        # the dispatcher (logs every decision, handles the
                        # deterministic "open X" launch backstop + the "that was
                        # wrong" miss-flag) and decline to agent.respond for the
                        # rest. Kill-switch/wake/STT/TTS paths are untouched.
                        from brain import agent
                        from dispatch import bridge
                        reply = bridge.handle(user_text, agent.respond)
                    else:
                        brain_lane = "chat"
                        reply = llm.think(user_text)
            except Exception as e:
                # One bad turn must never kill the session (rule: stay killable,
                # stay alive). Includes Ollama down, a tool blowing up, etc.
                reply = _turn_error_reply(e)
                state_bus.event(f"turn error: {type(e).__name__}")

            # Ask-and-learn: if Jarvis just admitted it can't do something,
            # invite a lesson; if a lesson is pending, the next actionable
            # utterance becomes a taught routine for the original phrase.
            global _pending_learn
            if _pending_learn:
                lesson = _desktop_intent(_WAKE_RE.sub("", user_text.strip()))
                if lesson is not None:
                    from routines import store as routine_store
                    from brain.agent import _ARG_NAME as _an
                    tool, arg = lesson
                    aname = _an.get(tool)
                    routine_store.upsert(
                        _pending_learn[:40].lower().replace(" ", "-"),
                        _pending_learn.lower(),
                        [{"tool": tool,
                          "args": ({aname: arg} if aname and arg else {})}])
                    reply = (f"Learned, sir. From now on, "
                             f"'{_pending_learn}' will do exactly that.")
                _pending_learn = None
            elif reply and any(p in reply.lower() for p in
                               ("can't do that yet", "couldn't find an app",
                                "i couldn't do that", "i'm not sure what to",
                                "i had trouble with that")):
                # Lost on how to do something -> ask and remember the answer.
                _pending_learn = user_text.strip()
                reply += (" Tell me what to do — say it as a command — "
                          "and I'll remember it for next time.")

            # Lane label for the thought log (which subsystem answered).
            # Inside its own guard: an exception EARLY in the turn leaves these
            # names unbound, and an unhandled NameError here would kill the
            # whole session (defeating the per-turn containment above).
            try:
                lane = brain_lane or (
                    "time" if datetime_reply is not None else
                    "task" if task_text is not None else
                    "screen" if (screen_ctl is not None or is_screen_capture
                                 or is_screen_describe) else
                    "notes" if note_req is not None else
                    "tasks" if task_req is not None else
                    "weather" if weather_req is not None else
                    "news" if news_req is not None else
                    "desktop" if desktop_req is not None else
                    "dispatch" if _is_dispatch(_WAKE_RE.sub("", user_text.strip())) else
                    "search" if (search_query is not None or ai_req is not None) else
                    "files" if file_req is not None else
                    "email" if (is_email or is_email_send) else
                    "calendar" if is_calendar else
                    "briefing" if is_briefing else
                    "learning" if (learn_topic or know_topic or is_learn_progress
                                   or is_learn_resume or is_learn_pause) else
                    "routine" if routine_reply is not None else "other")
            except Exception:
                lane = "error"

            # Record WHICH matcher won and which others fired (H4). Uses the
            # locals() snapshot taken where every matcher has been evaluated.
            try:
                route_reason = _record_route(lane, locals())
            except Exception:
                route_reason = None

            # One-line turn diagnostic: which subsystem handled the utterance.
            # When "X didn't work", this line is the first thing to check.
            print(f"[turn] lane={lane}  heard={user_text[:60]!r}")
            _trace_turn(user_text, lane, reply, route_reason)  # one row per turn
            print(f"Jarvis: {reply}")
            if reply:
                state_bus.event(f"reply: {reply[:40]}")
                _say(speak, recorder, reply)
                # Thought log: every turn, every lane (memory/thoughts/).
                try:
                    from brain import thoughts
                    thoughts.log_turn(user_text, reply, lane)
                except Exception:
                    pass
                # Sync gap fix: trigger-lane replies (desktop/tasks/email/...)
                # were spoken but never entered working memory or the journal,
                # so the model didn't KNOW what it had just done. The brain
                # lanes (chat/agent) record themselves.
                if brain_lane in (None, "rag"):   # rag doesn't self-record
                    try:
                        llm.record_exchange(user_text, reply)
                    except Exception:
                        pass
                # Working-memory budget: keep messages[] bounded once per turn.
                # Best-effort and additive — summarizes overflow into vault/raw/
                # (or plain-truncates if the local model is down) and never
                # touches journal.md. See brain/memory_budget.py.
                try:
                    from brain import memory_budget
                    memory_budget.maybe_trim()
                except Exception:
                    pass

            if STOP.is_set():
                break

            # Follow-up window: stay hot for FOLLOW_UP_TIMEOUT seconds.
            state_bus.publish(state_bus.LISTENING)
            user_text = listen_for_followup(recorder, FOLLOW_UP_TIMEOUT)

        # Inner loop ended (timeout or STOP): back to idle until the next wake word.
        state_bus.publish(state_bus.IDLE, mic_level=0.0,
                          objective={"label": "STANDBY", "pct": 100})
