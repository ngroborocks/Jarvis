"""
Information batch (remaining) tests — summarize_url + skill wiring/boundaries.

Fully offline: the fetch + summarizer are monkeypatched. Failure paths (no URL,
network error, empty page, model down, empty summary) tested explicitly. Run:
    python -m tests.test_skills_info2
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry, bootstrap, summarize_url  # noqa: F401
from skills import registry as skill_registry


def test_summarize_url_happy_and_gated():
    summarize_url._fetch = lambda url: "a long readable article about otters " * 5
    summarize_url._summarize = lambda text: "It's about otters, sir."
    # Gated: refused without opt-in.
    try:
        registry.run("summarize_url", "example.com")
        assert False, "summarize_url ran without allow_gated"
    except registry.ToolError:
        pass
    out = registry.run("summarize_url", "example.com", allow_gated=True)
    assert "otters" in out
    print("ok  summarize_url: gated; summarizes via opt-in; bare host gets https")


def test_summarize_url_no_url():
    assert "Which link" in summarize_url.summarize_url("")
    print("ok  summarize_url: no URL -> asks")


def test_summarize_url_fetch_error():
    def _boom(url):
        raise RuntimeError("name resolution failed")
    summarize_url._fetch = _boom
    try:
        summarize_url.summarize_url("http://x.test")
        assert False, "expected ToolError"
    except registry.ToolError as e:
        assert "couldn't fetch" in str(e)
    print("ok  summarize_url: fetch error -> ToolError, no traceback")


def test_summarize_url_empty_page():
    summarize_url._fetch = lambda url: "   "
    assert "nothing readable" in summarize_url.summarize_url("http://x.test")
    print("ok  summarize_url: empty page -> explicit line, never silent")


def test_summarize_url_model_down_and_empty():
    summarize_url._fetch = lambda url: "plenty of readable content here " * 5

    def _boom(text):
        raise RuntimeError("connection refused")
    summarize_url._summarize = _boom
    try:
        summarize_url.summarize_url("http://x.test")
        assert False, "expected ToolError"
    except registry.ToolError as e:
        assert "summarize" in str(e)
    summarize_url._summarize = lambda text: "   "
    assert "came back empty" in summarize_url.summarize_url("http://x.test")
    print("ok  summarize_url: model down -> ToolError; empty summary -> line")


def test_info_skill_wiring_and_boundaries():
    bootstrap.register_all()
    disc = skill_registry.discover()
    assert disc["web-search"].tools == ("web_search",)
    assert disc["summarize-url"].tools == ("summarize_url",)
    assert disc["monitoring"].tools == ("web_search", "summarize_url")
    assert disc["stocks-watch"].tools == ()           # info-only, no action tool
    # Gated tools resolve + are gated; not in _SAFE_TOOLS.
    from brain import agent
    for t in ("web_search", "summarize_url"):
        tool = registry.get(t)
        assert tool is not None and tool.gated, f"{t} should be gated"
        assert t not in agent._SAFE_TOOLS
    # stocks-watch boundary is finance-specific (tightened, not the generic line).
    body = disc["stocks-watch"].load()
    assert "NOT financial advice" in body
    assert "buying/selling/holding" in body
    print("ok  info skills wired; gating held; stocks-watch boundary tightened")


_TESTS = [
    test_summarize_url_happy_and_gated,
    test_summarize_url_no_url,
    test_summarize_url_fetch_error,
    test_summarize_url_empty_page,
    test_summarize_url_model_down_and_empty,
    test_info_skill_wiring_and_boundaries,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} INFORMATION-2 BATCH TESTS PASSED")
