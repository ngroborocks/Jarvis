"""
Live check for the tool-calling brain. Run: python -m brain._agent_check

Sends REAL turns through brain.agent against the local Ollama model, with
registry.run intercepted so we record what the model WOULD execute without
actually driving windows. Verifies BOTH directions of the routing:
  - action requests (natural phrasing, no keywords) -> the right tool + arg
  - plain conversation -> NO tool calls, a spoken in-persona reply
"""

import sys

from brain import agent
from tools import bootstrap, registry

PASS, FAIL = "PASS", "FAIL"
_results = []


def check(name, ok, detail=""):
    _results.append(ok)
    print(f"[{'  ok ' if ok else 'FAIL!'}] {name}" + (f"  ->  {detail}" if detail else ""))


def main():
    bootstrap.register_all()

    calls: list[tuple[str, tuple]] = []
    real_run = registry.run

    def spy_run(name, *args, **kwargs):
        calls.append((name, args))
        if name == "window_list":
            return "Open windows, sir: Chrome; Notepad."
        if name == "ai_search":
            return "Analysts expect a large raise; details vary by report."
        if name == "web_search":
            return "The Burj Khalifa is the tallest building."
        return f"{name} ok"

    registry.run = spy_run
    try:
        cases = [
            # natural action phrasings the keyword router does NOT catch:
            ("could you get chrome back on the screen for me",
             {"window_restore", "window_focus", "window_maximize"}, "chrome"),
            ("i need a fresh browser tab please", {"browser_tab"}, None),
            ("get spotify out of my way", {"window_minimize", "window_close"},
             "spotify"),
            # gated search (rule #6 turn gate opens on these words):
            # ask_grok executes through registry as ai_search(provider=grok),
            # so the spy may record either name:
            ("make a query with grok about the spacex ipo",
             {"ask_grok", "ai_search"}, "spacex"),
            ("search the web for the tallest building", {"web_search"},
             "tallest"),
            # plain chat — must NOT call tools:
            ("what's your opinion on black holes", set(), None),
            ("thanks, that was helpful", set(), None),
            # confabulation trap — NO tool exists for this; it must not claim
            # success (and must call nothing):
            ("add a note saying buy milk tomorrow", set(), None),
        ]
        for text, want_tools, want_arg in cases:
            calls.clear()
            reply = agent.respond(text)
            used = {n for n, _ in calls}
            if want_tools:
                tool_ok = bool(used & want_tools)
                arg_ok = (want_arg is None or any(
                    want_arg in str(a).lower() for _, ar in calls for a in ar))
                check(f"ACT  {text!r}", tool_ok and arg_ok,
                      f"called {[(n, a) for n, a in calls]} | said: {reply[:60]}")
            else:
                check(f"CHAT {text!r}", not used and len(reply) > 3,
                      f"tools={list(used) or 'none'} | said: {reply[:70]}")
    finally:
        registry.run = real_run

    n_fail = _results.count(False)
    print(f"\nSUMMARY: {len(_results) - n_fail} pass, {n_fail} FAIL")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
