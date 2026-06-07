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

from state import STOP
from brain import llm
from voice.stt import listen_for_followup
from agents import dispatch as agent_dispatch
from agents import notify
from routines import engine as routines
from tools import registry

# Explicit web-search triggers (rule #6: gated; only these phrases open the gate).
_WEBSEARCH_PREFIXES = (
    "search the web for", "search online for", "search the internet for",
    "look up", "google", "web search",
)

# Force a specific AI provider for this query, bypassing the complexity router.
_AI_PROVIDER_PREFIXES = {
    "ask gemini": "gemini", "ask grok": "grok", "ask grock": "grok",
}

# How long the mic stays hot after Jarvis speaks, so Neil can reply without the
# wake word. Bumped from 5s — gives more time to start a follow-up.
FOLLOW_UP_TIMEOUT = 10.0

# Phrases that trigger a journal reload (case-insensitive substring match).
_RELOAD_TRIGGERS = ("reload from journal", "reload journal", "reload the journal")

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


def run(recorder, speak, wake_word: str = "Hey Jarvis") -> None:
    print(f'Ready. Say "{wake_word}" then talk. Ctrl+C to quit.')
    on_done = _make_on_done(speak, recorder)
    while True:
        STOP.clear()
        user_text = recorder.text()          # blocks until wake word + speech
        if not user_text:
            continue

        # Inner loop: one turn + follow-up chain (no wake word needed). Exits when
        # the follow-up window times out (user_text = None) or STOP fires.
        while user_text and not STOP.is_set():
            print(f"You: {user_text}")

            # --- special commands (no LLM call — rule #1) ---
            # Order: dispatch + reload (explicit), then routines (deterministic,
            # taught rules), then the LLM as the fallback. routines.handle returns
            # None when the utterance isn't a routine, so normal turns fall through.
            ai_req = _ai_provider_request(user_text)
            search_query = _websearch_query(user_text)
            is_special = _is_dispatch(user_text) or _is_reload(user_text) \
                or ai_req is not None or search_query is not None
            routine_reply = None if is_special else routines.handle(user_text)
            if _is_dispatch(user_text):
                reply = agent_dispatch.dispatch(_dispatch_prompt(user_text), on_done)
            elif _is_reload(user_text):
                reply = llm.reload_journal()
            elif ai_req is not None:
                reply = _do_ai_search(*ai_req)
            elif search_query is not None:
                reply = _do_websearch(search_query)
            elif routine_reply is not None:
                reply = routine_reply
            else:
                reply = llm.think(user_text)

            print(f"Jarvis: {reply}")
            if reply:
                _say(speak, recorder, reply)

            if STOP.is_set():
                break

            # Follow-up window: stay hot for FOLLOW_UP_TIMEOUT seconds.
            user_text = listen_for_followup(recorder, FOLLOW_UP_TIMEOUT)
