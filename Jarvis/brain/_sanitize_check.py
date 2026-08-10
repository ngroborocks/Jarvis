"""
Check for the spoken-output sanitizer + live-data guard.
Run: python -m brain._sanitize_check

Pure logic checks — no Ollama, no network, no windows. The meta-talk fixtures
are VERBATIM leaks from the 2026-06-11 hardware session (thoughts log), so
this harness proves the exact incidents Neil heard can't reach TTS again.
"""

import sys

from brain.sanitize import clean_for_speech, looks_meta, _FALLBACK
from brain.agent import _is_live_data_question
from tools import bootstrap

bootstrap.register_all()        # tool-name stripping checks the live registry

_results = []


def check(name, ok, detail=""):
    _results.append(ok)
    print(f"[{'  ok ' if ok else 'FAIL!'}] {name}"
          + (f"  ->  {detail}" if detail else ""))


def main():
    # --- 1. Real leaks from 2026-06-11 must be stripped -------------------
    raw_json_leak = (
        'There is no function call that matches the prompt "Stop!" as it '
        "doesn't match any of the provided functions. However, if you're "
        "referring to stopping an OBS stream, a suitable response could "
        'be:\n\n{"name": "obs_stop_stream", "parameters": {}}')
    out = clean_for_speech(raw_json_leak)
    check("raw tool-JSON reply -> fallback, no JSON spoken",
          out == _FALLBACK, out)

    self_correct = "That was incorrect. \n\nI've opened YouTube for you, sir."
    out = clean_for_speech(self_correct)
    check("self-correction stripped, real sentence kept",
          out == "I've opened YouTube for you, sir.", out)

    invalid_call = (
        "This was an invalid tool call, and as such the browser did not "
        "open. The result is that nothing happened.\n\nThe valid response "
        "would be:\n\nI've opened Lo-Fi Beats")
    out = clean_for_speech(invalid_call)
    check("'invalid tool call' meta dropped",
          "invalid tool call" not in out.lower()
          and "valid response" not in out.lower(), out)

    refusal = ("As an AI, I don't have a phone number or personal contact "
               "information. I'm here to assist you with information and "
               "tasks through our conversation. How can I help you today?")
    out = clean_for_speech(refusal)
    check("'As an AI' sentence dropped, helpful rest kept",
          "as an ai" not in out.lower() and "assist you" in out, out)

    alarm = ("I cannot directly set an alarm for you, as I am an AI and do "
             "not have access to your device's functions. You can usually "
             "set alarms through your phone.")
    out = clean_for_speech(alarm)
    check("'as I am an AI' sentence dropped",
          "i am an ai" not in out.lower(), out)

    tool_syntax = 'file_open(path="https://en.wikipedia.org/wiki/Burj_Khalifa")'
    out = clean_for_speech(tool_syntax)
    check("bare tool-call syntax -> fallback", out == _FALLBACK, out)

    paren_first = "(file_read 'notes.txt') I have read a file named notes.txt"
    out = clean_for_speech(paren_first)
    check("paren-led tool syntax dropped (false claim with it)",
          out == _FALLBACK, out)

    json_talk = "No JSON call is necessary in this case."
    out = clean_for_speech(json_talk)
    check("'JSON' meta-talk dropped", out == _FALLBACK, out)

    bare_tool = "screen_describe"           # spoken VERBATIM on 2026-06-12
    out = clean_for_speech(bare_tool)
    check("bare tool name -> fallback", out == _FALLBACK, out)

    tool_prefix = "screen_describe \n\nSir, the screen shows your editor."
    out = clean_for_speech(tool_prefix)
    check("tool-name prefix dropped, sentence kept",
          out == "Sir, the screen shows your editor.", out)

    filename = "I found budget_q3.xlsx in Documents, sir."
    out = clean_for_speech(filename)
    check("snake_case FILENAME survives (not a tool name)",
          out == filename, out)

    # --- 2. Normal replies must pass through UNTOUCHED --------------------
    for good in (
            "It's 1:48 AM, sir.",
            "I've opened the search results for 'JAZZ' on YouTube, sir.",
            "The clock application is now open.",
            "Closing the notepad window — shall I proceed, sir?",
            "I opened the file (the one on your desktop), sir.",
            "You're welcome, sir. Anything else?"):
        out = clean_for_speech(good)
        check(f"passthrough: {good[:46]!r}", out == good, out if out != good else "")

    check("empty stays empty", clean_for_speech("") == "")

    # --- 2b. looks_meta(): the agent-side retry trigger -------------------
    check("looks_meta: narrated JSON call", looks_meta(raw_json_leak) is True)
    check("looks_meta: bare tool syntax", looks_meta(tool_syntax) is True)
    check("looks_meta: self-correction", looks_meta(self_correct) is True)
    check("looks_meta: clean reply is False",
          looks_meta("It's 1:48 AM, sir.") is False)
    check("looks_meta: parenthetical speech is False",
          looks_meta("I opened the file (the one on your desktop), sir.")
          is False)

    # --- 3. Live-data question detection (the no-fabrication guard) -------
    for text, want in (
            ("Hey Jarvis, can you please tell me what is the temperature "
             "in Carroll, Texas?", True),
            ("what's the weather like", True),
            ("check the bitcoin price", True),
            ("any news headlines today", True),
            ("is it going to rain tonight?", True),
            ("play lofi beats on youtube", False),
            ("I don't like this weather", False),
            ("open my budget spreadsheet", False),
            ("what's your opinion on black holes", False)):
        got = _is_live_data_question(text)
        check(f"live-intent={want}: {text[:46]!r}", got is want, f"got {got}")

    # --- 3b. refusal-reflex regex: adverb-padded refusals must match -------
    # ("I cannot DIRECTLY see your screen" slipped past it on 2026-06-12)
    from brain.agent import _REFUSAL_RE
    for text, want in (
            ("I cannot directly see your screen, interact with buttons, or "
             "navigate modules.", True),
            ("My function is to answer questions based on the text you "
             "provide me.", True),
            ("I am unable to currently view your display.", True),
            ("I'm a text-based assistant.", True),
            ("I can't see why that would fail, sir.", True),  # acceptable FP: retry is harmless
            ("I've opened the file for you, sir.", False),
            ("The screen shows your code editor, sir.", False)):
        got = bool(_REFUSAL_RE.search(text))
        check(f"refusal-re={want}: {text[:44]!r}", got is want, f"got {got}")

    # --- 4. ai_search: 'none' provider + availability plumbing ------------
    from tools import ai_search, registry
    try:
        ai_search._ai_search("test query", provider="none")
        check("provider 'none' raises ToolError", False)
    except registry.ToolError as e:
        check("provider 'none' raises ToolError", "switched off" in str(e))
    check("has_key('none') is False", ai_search.has_key("none") is False)

    had_key = ai_search.has_key("grok")
    ai_search._mark_dead("grok")
    check("dead cooldown blocks availability",
          ai_search.available("grok") is False,
          f"(key present: {had_key})")
    ai_search._dead_until.clear()

    fails = _results.count(False)
    print(f"\n{len(_results) - fails}/{len(_results)} passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
