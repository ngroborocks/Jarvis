"""
Explicit-search routing tests (Task 2). Web search fires ONLY on an explicit
trigger; non-search requests (use account X, launch Valorant, click the button)
never route to a search lane. "use account X" gets an honest capability reply.
web_search stays gated. Run:  python -m tests.test_search_explicit
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice import loop
from tools import registry, bootstrap


def test_explicit_search_triggers_route_to_search():
    cases = {
        "search bitcoin price": "bitcoin price",
        "deep search the new GPUs": "the new GPUs",
        "deep search for quantum computing": "quantum computing",
        "search the web for cat videos": "cat videos",
        "look up the capital of Peru": "the capital of Peru",
        "search up tonight's scores": "tonight's scores",
    }
    for phrase, expected in cases.items():
        q = loop._websearch_query(phrase)
        assert q is not None and expected.lower() in q.lower(), f"{phrase!r} -> {q!r}"
    print("ok  explicit 'search / deep search / look up X' -> web search query")


def test_non_search_requests_never_search():
    for phrase in ("use account neocloup.999", "sign in with google",
                   "log into my email", "launch Valorant",
                   "click the library button", "use the cursor to scroll down",
                   "what's the weather", "open OBS"):
        assert loop._websearch_query(phrase) is None, f"{phrase!r} must not web-search"
        assert loop._ai_provider_request(phrase) is None, f"{phrase!r} must not ai-search"
    print("ok  non-search requests never route to web/ai search")


def test_file_search_not_hijacked_as_web():
    for phrase in ("search for files about taxes", "search for a file called notes",
                   "find my budget spreadsheet"):
        assert loop._websearch_query(phrase) is None, f"{phrase!r} is a FILE search"
    print("ok  file-search phrasings are not treated as web search")


def test_account_requests_get_honest_reply():
    for phrase in ("use account neocloup.999", "Jarvis, use account neocloup.999",
                   "sign in with google", "log into my bank", "login to steam"):
        r = loop._account_request(phrase)
        assert r is not None and "can't sign into accounts" in r.lower(), phrase
    # Non-account requests are not captured.
    for phrase in ("search bitcoin", "launch valorant", "what time is it"):
        assert loop._account_request(phrase) is None, phrase
    print("ok  account/sign-in -> honest 'can't sign into accounts' (not search)")


def test_account_request_is_special_and_handled_before_brain():
    import inspect
    src = inspect.getsource(loop.run)
    assert "account_req is not None" in src.split("is_special")[1][:400], \
        "account_req must be in the is_special priority guard"
    assert "elif account_req is not None:" in src, \
        "account_req must be handled in the routing chain (before the brain)"
    print("ok  account_req gated into is_special + handled before the brain")


def test_web_search_stays_gated():
    bootstrap.register_all()
    assert registry.get("web_search").gated is True
    from brain import agent
    assert "web_search" not in agent._SAFE_TOOLS
    print("ok  web_search stays gated and out of _SAFE_TOOLS")


_TESTS = [
    test_explicit_search_triggers_route_to_search,
    test_non_search_requests_never_search,
    test_file_search_not_hijacked_as_web,
    test_account_requests_get_honest_reply,
    test_account_request_is_special_and_handled_before_brain,
    test_web_search_stays_gated,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} EXPLICIT-SEARCH TESTS PASSED")
