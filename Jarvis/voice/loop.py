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

import threading
import time

from state import STOP
from brain import llm
from voice.stt import listen_for_followup
from agents import dispatch as agent_dispatch
from agents import notify
from routines import engine as routines
from tools import registry
from ui import state_bus

# Explicit web-search triggers (rule #6: gated; only these phrases open the gate).
_WEBSEARCH_PREFIXES = (
    "search the web for", "search online for", "search the internet for",
    "look up", "google", "web search",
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

# Screen triggers (Phase 4C).
_SCREEN_CAPTURE_PREFIXES = ("take a screenshot", "screenshot", "capture my screen")
_SCREEN_DESCRIBE_PREFIXES = ("what's on my screen", "what is on my screen",
                              "describe my screen", "look at my screen")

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
    """Return the search query if `text` is an explicit web-search request, else None."""
    t = text.strip().lower()
    for pre in _WEBSEARCH_PREFIXES:
        if t.startswith(pre):
            return text.strip()[len(pre):].strip(" ,.?")
    return None


def _ai_provider_request(text: str) -> tuple[str, str] | None:
    """Return (provider, query) if text is 'ask gemini/grok ...', else None."""
    t = text.strip().lower()
    for pre, provider in _AI_PROVIDER_PREFIXES.items():
        if t.startswith(pre):
            return provider, text.strip()[len(pre):].strip(" ,.?")
    return None


def _do_websearch(query: str) -> str:
    """Run the GATED web-search tool (rule #6 — explicit opt-in only here)."""
    if not query:
        return "What would you like me to search for, sir?"
    try:
        return registry.run("web_search", query, allow_gated=True)
    except registry.ToolError as e:
        return f"I couldn't search just now, sir. ({e})"


def _file_op(text: str) -> tuple[str, str] | None:
    """Return (op, arg) if text matches a file trigger, else None.
    op is one of: search, open, summarize."""
    t = text.strip().lower()
    for pre in _FILE_SEARCH_PREFIXES:
        if t.startswith(pre):
            return "search", text.strip()[len(pre):].strip(" ,.?")
    for pre in _FILE_OPEN_PREFIXES:
        if t.startswith(pre):
            return "open", text.strip()[len(pre):].strip(" ,.?")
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
    # Find the first directory whose name contains the project name.
    pn = project_name.lower().rstrip(" project")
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
    import os
    from agents import config as agent_config
    original = agent_config.CLAUDE_WORKDIR
    agent_config.CLAUDE_WORKDIR = str(found_dir)
    reply = agent_dispatch.dispatch(
        f"Review and improve the project in the current directory.", on_done)
    agent_config.CLAUDE_WORKDIR = original
    return reply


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


def _dispatch_prompt(text: str) -> str:
    """Strip a leading 'Claude,' address so what's left is the actual task."""
    t = text.strip()
    low = t.lower()
    for pre in _DISPATCH_PREFIXES:
        if low.startswith(pre):
            return t[len(pre):].strip(" ,")
    return t


def _say(speak, recorder, text: str) -> None:
    """Speak with the mic muted (rule #5), serialized against other speech."""
    with _speak_lock:
        state_bus.publish(state_bus.SPEAKING, jarvis_text=text)
        recorder.set_microphone(False)
        try:
            speak(text)
        finally:
            recorder.set_microphone(True)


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
    try:
        from voice.audio_level import MicLevelMonitor
        monitor = MicLevelMonitor(recorder)
        monitor.start()
        if not monitor.available():
            return                              # cosmetic fallback; nothing to do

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
    except Exception as e:
        print(f"[loop] mic-level publisher disabled (non-fatal): {e}")


def run(recorder, speak, wake_word: str = "Hey Jarvis") -> None:
    print(f'Ready. Say "{wake_word}" then talk. Ctrl+C to quit.')
    on_done = _make_on_done(speak, recorder)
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
        while user_text and not STOP.is_set():
            print(f"You: {user_text}")
            # Show the captured utterance and switch the orb to "processing".
            state_bus.publish(state_bus.THINKING, user_text=user_text, jarvis_text="")

            # --- special commands (no LLM call — rule #1) ---
            # Order: dispatch + reload (explicit), then routines (deterministic,
            # taught rules), then the LLM as the fallback. routines.handle returns
            # None when the utterance isn't a routine, so normal turns fall through.
            t_low = user_text.strip().lower()
            ai_req = _ai_provider_request(user_text)
            search_query = _websearch_query(user_text)
            file_req = _file_op(user_text)
            handoff_project = _handoff_project(user_text)
            is_inbox = any(t in t_low for t in _INBOX_TRIGGERS)
            is_index_refresh = any(t in t_low for t in _INDEX_REFRESH_TRIGGERS)
            is_screen_capture = any(t_low.startswith(t) for t in _SCREEN_CAPTURE_PREFIXES)
            is_screen_describe = any(t_low.startswith(t) for t in _SCREEN_DESCRIBE_PREFIXES)
            datetime_reply = _datetime_reply(user_text)
            is_special = (_is_dispatch(user_text) or _is_reload(user_text)
                          or ai_req is not None or search_query is not None
                          or file_req is not None or handoff_project is not None
                          or is_inbox or is_index_refresh
                          or is_screen_capture or is_screen_describe
                          or datetime_reply is not None)
            routine_reply = None if is_special else routines.handle(user_text)
            if datetime_reply is not None:
                reply = datetime_reply
            elif _is_dispatch(user_text):
                state_bus.event("dispatch: Claude job")
                state_bus.publish(objective={"label": "DISPATCH ACTIVE", "pct": 50})
                reply = agent_dispatch.dispatch(_dispatch_prompt(user_text), on_done)
            elif _is_reload(user_text):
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
            elif is_screen_describe:
                reply = registry.run("screen_describe")
            elif is_screen_capture:
                reply = registry.run("screen_capture")
            elif routine_reply is not None:
                reply = routine_reply
            else:
                reply = llm.think(user_text)

            print(f"Jarvis: {reply}")
            if reply:
                state_bus.event(f"reply: {reply[:40]}")
                _say(speak, recorder, reply)

            if STOP.is_set():
                break

            # Follow-up window: stay hot for FOLLOW_UP_TIMEOUT seconds.
            state_bus.publish(state_bus.LISTENING)
            user_text = listen_for_followup(recorder, FOLLOW_UP_TIMEOUT)

        # Inner loop ended (timeout or STOP): back to idle until the next wake word.
        state_bus.publish(state_bus.IDLE, mic_level=0.0,
                          objective={"label": "STANDBY", "pct": 100})
