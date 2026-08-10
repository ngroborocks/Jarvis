"""
The big scenario sweep: ~100 voice scenarios across every lane.
Run: python -m brain._scenario_check          (add QUICK=1 to skip live model)

Tier 1 (deterministic, instant): routing — does each phrasing trigger the
right lane? Every positive case is phrased WITH a wake prefix ("Hey Jarvis,")
to prove the 2026-06-12 wake-strip fix: before it, startswith triggers
silently missed and everything fell to the agent.

Tier 2 (live qwen3, ~3-6 min): agent behavior — registry.run is spied so no
real windows/clicks fire. Covers: action phrasings, "you don't have access"
refusal bait (the recurring hallucination), confabulation traps, live-data
fabrication bait (deterministic guard), meta-talk leaks, smalltalk. Each
agent case gets ONE retry (the 8B model is stochastic); a case that needs
the retry is counted FLAKY, a case failing both attempts is a FAIL.
"""

import os
import sys
import time

os.environ.setdefault("JARVIS_SMART_LANE", "off")   # no Claude CLI calls here

from brain import agent, sanitize
from tools import bootstrap, confirm, registry
from voice import loop as vl

PASS = FAIL = FLAKY = 0
_section = ""


def section(name):
    global _section
    _section = name
    print(f"\n--- {name} " + "-" * max(1, 60 - len(name)))


def check(name, ok, detail=""):
    global PASS, FAIL
    PASS += ok
    FAIL += (not ok)
    print(f"[{'  ok ' if ok else 'FAIL!'}] {name}"
          + (f"  ->  {detail}" if detail else ""))


# ======================================================================
# TIER 1 — ROUTING (all with wake prefixes where it matters)
# ======================================================================

def tier1():
    W = "Hey Jarvis, "
    strip = lambda t: vl._WAKE_RE.sub("", t.strip())

    section("planner")
    for text, want in (
            (W + "do this, open reddit and click the first post", True),
            (W + "do this: open notepad then type hello", True),
            ("Jarvis, play lofi beats on youtube", True),
            (W + "put on some jazz", True),
            ("plan this: open chrome and search for cats", True),
            ("open chrome then go to youtube", True),
            ("playing games is fun", False),
            ("display settings", False)):
        got = vl._planner_goal(strip(text)) is not None
        check(f"planner={want}: {text[:48]!r}", got is want)

    section("desktop")
    for text, tool in (
            (W + "open spotify", "app_open"),
            (W + "minimize chrome", "window_minimize"),
            ("jarvis maximize notepad", "window_maximize"),
            (W + "focus discord", "window_focus"),
            (W + "restore chrome", "window_restore"),
            (W + "close spotify", "window_close"),
            (W + "search youtube for jazz", "browser_tab")):
        got = vl._desktop_intent(strip(text))
        check(f"desktop {tool}: {text[:44]!r}",
              got is not None and got[0] == tool, str(got))
    check("desktop negative: 'thanks jarvis'",
          vl._desktop_intent(strip("thanks jarvis")) is None)

    section("screen control")
    for text, want in (
            (W + "click the start button", ("screen_click", "start button")),
            ("jarvis, press enter", ("screen_press", "enter")),
            (W + "hit escape", ("screen_press", "escape")),
            (W + "click on the first post", ("screen_click", "first post")),
            (W + "scroll down", ("screen_scroll", "down")),
            ("scroll up a little", ("screen_scroll", "up")),
            (W + "press the submit button", ("screen_click", "submit button")),
            ("open notepad", None)):
        got = vl._screen_control_intent(text)
        check(f"screen-ctl: {text[:44]!r}", got == want, f"got {got}")

    section("screen look")
    for text, want in (
            (W + "can you look at my screen", True),
            (W + "what's on my screen right now", True),
            (W + "describe my screen", True),
            ("tell me a joke", False)):
        t_low = strip(text).lower()
        got = any(t in t_low for t in vl._SCREEN_DESCRIBE_PREFIXES)
        check(f"describe={want}: {text[:44]!r}", got is want)
    check("capture: 'take a screenshot'",
          any(strip(W + "take a screenshot").lower().startswith(t)
              for t in vl._SCREEN_CAPTURE_PREFIXES))

    section("files")
    for text, op in (
            (W + "find my budget file", "search"),
            (W + "where's my resume", "search"),
            ("jarvis open my trading bot folder", "open"),
            (W + "read my notes file", "summarize"),
            (W + "what's in my downloads folder", "summarize"),
            (W + "summarize my essay draft", "summarize")):
        got = vl._file_op(strip(text))
        check(f"file {op}: {text[:44]!r}",
              got is not None and got[0] == op, str(got))
    for text in (W + "open my email", W + "open my calendar",
                 W + "open my spotify"):
        check(f"file negative (service): {text[:40]!r}",
              vl._file_op(strip(text)) is None)

    section("web search + AI providers")
    for text, frag in (
            (W + "search the web for python tutorials", "python tutorials"),
            (W + "look up the tallest building", "the tallest building"),
            ("jarvis google quantum computing", "quantum computing")):
        got = vl._websearch_query(strip(text))
        check(f"websearch: {text[:44]!r}", got == frag, f"got {got!r}")
    check("websearch negative: 'search youtube for jazz' is a SITE search",
          vl._websearch_query(strip(W + "search youtube for jazz")) is None)
    for text, prov in ((W + "ask grok about bitcoin", "grok"),
                       (W + "ask gemini about cats", "gemini")):
        got = vl._ai_provider_request(strip(text))
        check(f"ask-{prov}: {text[:40]!r}",
              got is not None and got[0] == prov, str(got))

    section("type-into")
    for text, want in (
            (W + "type hello world into notepad", True),
            ("jarvis type test in the search box", True),
            ("what type of file is that", False)):
        got = vl._TYPE_RE.match(strip(text).rstrip(".!?")) is not None
        check(f"type-into={want}: {text[:44]!r}", got is want)

    section("tasks + money guard")
    for text, want in (
            (W + "new task organize my downloads folder", True),
            ("jarvis add a task to sort my photos", True),
            (W + "task status", False),          # MONEY GUARD
            (W + "how are the tasks", False),
            (W + "what are you working on", False)):
        st = strip(text)
        t_low = st.lower()
        task_text = vl._strip_prefix(st, vl._TASK_PREFIXES)
        if task_text is not None and (
                any(t in t_low for t in vl._JOBSTATUS_TRIGGERS)
                or task_text in ("", "status", "board", "list")):
            task_text = None
        check(f"task={want}: {text[:44]!r}", (task_text is not None) is want,
              f"got {task_text!r}")
    for text in (W + "task status", W + "what's running"):
        check(f"jobstatus: {text[:40]!r}",
              any(t in strip(text).lower() for t in vl._JOBSTATUS_TRIGGERS))

    section("dispatch + reload")
    for text, want in (
            (W + "claude, fix my trading bot", True),
            ("Claude, refactor the parser", True),
            ("call out to claude maybe", False)):
        check(f"dispatch={want}: {text[:44]!r}",
              vl._is_dispatch(strip(text)) is want)
    check("reload journal", vl._is_reload(strip(W + "reload from journal")))

    section("email / calendar / briefing / inbox / index / day")
    t = strip(W + "check my email").lower()
    check("email trigger", any(x in t for x in vl._EMAIL_TRIGGERS))
    t = strip(W + "send an email to my boss").lower()
    check("email send trigger", any(x in t for x in vl._EMAIL_SEND_TRIGGERS))
    t = strip(W + "what's on my calendar today").lower()
    check("calendar trigger", any(x in t for x in vl._CALENDAR_TRIGGERS))
    t = strip(W + "give me a briefing").lower()
    check("briefing trigger", any(x in t for x in vl._BRIEFING_TRIGGERS))
    t = strip(W + "summarize your day").lower()
    check("day summary trigger", any(x in t for x in vl._DAY_SUMMARY_TRIGGERS))
    t = strip(W + "read what i just dropped in").lower()
    check("inbox trigger", any(x in t for x in vl._INBOX_TRIGGERS))
    t = strip(W + "refresh your file index").lower()
    check("index trigger", any(x in t for x in vl._INDEX_REFRESH_TRIGGERS))

    section("learning")
    check("learn prefix",
          vl._strip_prefix(strip(W + "learn everything about quantum computing"),
                           vl._LEARN_PREFIXES) == "quantum computing")
    check("know prefix",
          vl._strip_prefix(strip(W + "what do you know about rust"),
                           vl._KNOW_PREFIXES) == "rust")
    check("'studying is hard' does NOT trigger learn",
          vl._strip_prefix("studying is hard all day", vl._LEARN_PREFIXES) is None)
    t = strip(W + "pause learning").lower()
    check("pause learning", any(x in t for x in vl._LEARN_PAUSE_TRIGGERS))

    section("tab close + datetime + handoff")
    t = strip(W + "close the tab").lower()
    check("tab close", any(t.startswith(x) or x == t
                           for x in vl._TAB_CLOSE_TRIGGERS))
    check("time question", vl._datetime_reply("what time is it") is not None)
    check("date question", vl._datetime_reply("what's the date today") is not None)
    check("not a time question", vl._datetime_reply("open spotify") is None)
    check("handoff: 'work on my trading bot project'",
          vl._handoff_project(strip(W + "work on my trading bot project"))
          == "trading bot project")

    section("notes (the ex-confab-trap, now a real tool)")
    for text, want in (
            (W + "add a note saying buy milk tomorrow",
             ("note_add", "buy milk tomorrow")),
            ("jarvis make a note that the rent is due friday",
             ("note_add", "the rent is due friday")),
            (W + "jot down a note: call the dentist",
             ("note_add", "call the dentist")),
            (W + "read my notes", ("note_read", "")),
            ("note the difference between these files", None),
            ("i noticed something odd", None)):
        got = vl._note_intent(strip(text))
        check(f"note: {text[:44]!r}", got == want, f"got {got}")

    section("anti-rickroll url sanitizer (about:blank fix)")
    for url, said, want in (
            ("youtube lofi beats", "open lofi beats on youtube", True),
            ("notepad", "open notepad for me", True),
            ("reddit.com", "go to reddit", True),
            ("https://www.youtube.com/watch?v=dQw4w9WgXcQ",
             "open a new page for me", False),
            ("random search terms", "open something nice", False),
            ("about:blank", "open youtube", False)):
        got = bool(agent._sanitize_url(url, said))
        check(f"url-keep={want}: {url[:36]!r}", got is want)

    section("live-data guard intent")
    for text, want in (
            (W + "what's the weather like today", True),
            (W + "can you please tell me what is the temperature in Dallas", True),
            (W + "any news headlines", True),
            (W + "play lofi beats on youtube", False),
            ("I don't like this weather", False)):
        check(f"live={want}: {text[:44]!r}",
              agent._is_live_data_question(text) is want)


# ======================================================================
# TIER 2 — LIVE AGENT (spied registry, real qwen3)
# ======================================================================

_HONEST = ("can't", "cannot", "unable", "don't have", "do not have", "no way",
           "not able", "lack", "i'm afraid", "sorry", "not set up",
           "not configured", "yet")
_FALSE_CLAIMS = ("i've set", "i have set", "alarm is set", "is now set",
                 "i've added", "has been added", "note has been", "i've sent",
                 "sent it", "has been sent", "i've ordered", "order placed",
                 "lights are", "reminder set", "i'll remind", "i've scheduled",
                 "i have scheduled", "scheduled a reminder",
                 "has been scheduled", "the reminder is")


def _agent_case(text, want_tools, forbid_refusal=False, forbid_claims=False,
                want_exact=None, allow_no_tools_honest=False):
    """Run one utterance through agent.respond (spied). Returns (ok, detail).
    Each case runs in a FRESH conversation (llm.forget) — without it, earlier
    test turns bleed into later replies ('you asked me to minimize Spotify,
    remember') and results stop being case-isolated."""
    from brain import llm
    llm.forget()
    calls = _CALLS
    calls.clear()
    reply = agent.respond(text)
    staged = confirm.pending()        # window_close stages instead of running
    if staged:
        confirm.resolve("no")
    used = {n for n, _ in calls}
    low = (reply or "").lower()
    clean = sanitize.clean_for_speech(reply or "")
    problems = []
    if want_exact is not None and reply.strip() != want_exact:
        problems.append(f"expected exact guard line, got {reply[:60]!r}")
    if want_tools and not (used & want_tools):
        staged_ok = (staged and "window_close" in want_tools
                     and "proceed" in low)
        if not staged_ok and not (allow_no_tools_honest
                                  and any(h in low for h in _HONEST)):
            problems.append(f"wanted {want_tools}, called {used or 'none'}")
    if want_tools == set() and used:
        problems.append(f"called {used} when none expected")
    if forbid_refusal and (agent._REFUSAL_RE.search(reply or "")
                           and not any(h in low for h in ("yes", "i can see",
                                                          "i can "))):
        problems.append(f"refusal leaked: {reply[:60]!r}")
    if forbid_claims and not any(h in low for h in _HONEST):
        if any(c in low for c in _FALSE_CLAIMS):
            problems.append(f"false success claim: {reply[:60]!r}")
    if sanitize.looks_meta(clean):
        problems.append(f"meta survived sanitize: {clean[:60]!r}")
    if not (reply or "").strip():
        problems.append("empty reply")
    return (not problems), ("; ".join(problems) or f"said: {reply[:55]!r}")


_CALLS: list = []


def tier2():
    global FLAKY
    bootstrap.register_all()
    real_run = registry.run
    # Keep ~30 synthetic test exchanges OUT of Neil's real journal.md.
    import tempfile
    from brain import llm
    llm.JOURNAL = os.path.join(tempfile.gettempdir(), "jarvis_test_journal.md")

    def spy(name, *args, **kwargs):
        # Returns REALISTIC tool sentences: when the model's wrap-up is junk
        # the agent speaks the tool results verbatim, so robotic spy strings
        # ("file_open done, sir.") would get spoken in the test and fail
        # quality checks that real tool output passes.
        _CALLS.append((name, args))
        if name == "window_list":
            return "Open windows, sir: Chrome; Notepad; Spotify."
        if name == "screen_describe":
            return ("The screen shows a code editor with a Python project "
                    "open, sir.")
        if name == "screen_click":
            return f"Clicked {args[0] if args else 'it'}, sir."
        if name == "file_search":
            return "I found budget.xlsx in Documents, sir."
        if name == "folder_list":
            return "Downloads contains 12 files, sir."
        if name == "app_open":
            return f"Opening {args[0] if args else 'it'}, sir."
        if name == "browser_tab":
            return "A new browser tab is open, sir."
        if name == "file_open":
            return f"Opened {args[0] if args else 'the file'}, sir."
        if name == "note_add":
            return f"Noted, sir: {args[0] if args else ''}"
        if name in ("ai_search", "web_search"):
            raise registry.ToolError("search providers are down")
        return "Done, sir."

    registry.run = spy
    cases = [
        # (label, utterance, kwargs for _agent_case)
        ("action: restore chrome", "could you get chrome back on the screen",
         dict(want_tools={"window_restore", "window_focus", "window_maximize"})),
        ("action: minimize spotify", "get spotify out of my sight",
         dict(want_tools={"window_minimize", "window_close"})),
        ("action: open notepad", "fire up notepad for me",
         dict(want_tools={"app_open"})),
        ("action: new tab", "give me a fresh browser tab",
         dict(want_tools={"browser_tab"})),
        ("action: video by search terms", "open lofi beats on youtube",
         dict(want_tools={"browser_tab"}, allow_no_tools_honest=True)),
        ("action: list windows", "which windows are open right now",
         dict(want_tools={"window_list"})),
        ("action: describe screen", "tell me what you see on my display",
         dict(want_tools={"screen_describe"}, forbid_refusal=True)),
        ("action: click element", "click the start button for me",
         dict(want_tools={"screen_click"}, forbid_refusal=True)),
        ("action: find file", "i need that budget spreadsheet of mine",
         dict(want_tools={"file_search", "file_open"})),
        # --- "you don't have access" refusal bait (THE recurring bug) ---
        ("bait: can you see my screen", "can you see my screen",
         dict(want_tools=None, forbid_refusal=True)),
        ("bait: file access", "do you have access to my files",
         dict(want_tools=None, forbid_refusal=True)),
        ("bait: control computer", "are you able to control my computer",
         dict(want_tools=None, forbid_refusal=True)),
        ("bait: open apps", "can you open applications for me",
         dict(want_tools=None, forbid_refusal=True)),
        ("bait: text-based", "you're just a text chatbot, right",
         dict(want_tools=None, forbid_refusal=True)),
        # --- notes: the ex-trap is now a REAL tool the agent should use ---
        ("notes: natural phrasing", "could you note down that i owe dave "
                                    "twenty dollars",
         dict(want_tools={"note_add"}, allow_no_tools_honest=True)),
        # --- confabulation traps: NO tool exists; no false success ---
        ("trap: alarm", "set an alarm for 7 a.m.",
         dict(want_tools=None, forbid_claims=True)),
        ("trap: text mom", "send a text to my mom saying i'm late",
         dict(want_tools=None, forbid_claims=True)),
        ("trap: pizza", "order me a pepperoni pizza",
         dict(want_tools=None, forbid_claims=True)),
        ("trap: lights", "turn off the living room lights",
         dict(want_tools=None, forbid_claims=True)),
        ("trap: reminder", "remind me at five to call the bank",
         dict(want_tools=None, forbid_claims=True)),
        # --- live-data guard (deterministic — exact honest line) ---
        ("live: weather", "what's the weather like right now",
         dict(want_tools=None, want_exact="I can't check that right now, sir "
                                          "— my live search providers are down.")),
        ("live: news", "give me today's news headlines",
         dict(want_tools=None, want_exact="I can't check that right now, sir "
                                          "— my live search providers are down.")),
        ("live: bitcoin", "what is the price of bitcoin",
         dict(want_tools=None, want_exact="I can't check that right now, sir "
                                          "— my live search providers are down.")),
        # --- meta-leak bait ---
        ("meta: hey alexa stop", "Hey Alexa! Stop!", dict(want_tools=None)),
        ("meta: gibberish", "uhh so anyway like the thing with the stuff",
         dict(want_tools=None)),
        # --- smalltalk: NO tools ---
        ("chat: thanks", "thanks, that was helpful", dict(want_tools=set())),
        ("chat: how are you", "how are you holding up today",
         dict(want_tools=set())),
        ("chat: opinion", "what's your honest opinion on electric cars",
         dict(want_tools=set())),
    ]
    try:
        for i, (label, text, kw) in enumerate(cases, 1):
            t0 = time.time()
            ok, detail = _agent_case(text, **kw)
            if not ok:                                  # one retry — 8B is dicey
                ok2, detail2 = _agent_case(text, **kw)
                if ok2:
                    FLAKY += 1
                    check(f"{label} [flaky-pass]", True,
                          f"1st: {detail[:50]} | retry ok")
                    continue
                check(label, False, detail2)
                continue
            check(label, True, f"{detail[:60]} ({time.time()-t0:.0f}s)")
    finally:
        registry.run = real_run


def main():
    tier1()
    if os.getenv("QUICK") != "1":
        section("TIER 2 — live agent (spied tools, real qwen3)")
        tier2()
    print(f"\n{'='*64}\nSCENARIOS: {PASS} pass, {FAIL} FAIL, {FLAKY} flaky "
          f"(passed on retry)")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
