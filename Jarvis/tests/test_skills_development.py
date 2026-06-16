"""
Development batch tests — devjobs (code_dispatch + regex_test) and skill wiring.

Pure-Python, NO network and NO spend: the Claude dispatch boundary is
monkeypatched, and regex_test is offline by nature. Failure paths (empty,
invalid pattern, no budget, dispatch error) are tested explicitly. Run:
    python -m tests.test_skills_development
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry, bootstrap, devjobs  # noqa: F401
from skills import registry as skill_registry


# --- regex_test (local, offline) ---------------------------------------------
def test_regex_match_and_groups():
    out = devjobs.regex_test(r"(\d+) ||| order 42 and 7")
    assert "2 match" in out and "'42'" in out
    print("ok  regex_test reports matches + groups")


def test_regex_no_match():
    out = devjobs.regex_test(r"zzz ||| hello world")
    assert "No match" in out
    print("ok  regex_test: explicit no-match line (never silent empty)")


def test_regex_invalid_pattern():
    out = devjobs.regex_test(r"( ||| text")
    assert "isn't a valid pattern" in out
    print("ok  regex_test: invalid pattern -> spoken error, no exception")


def test_regex_empty_and_compile_only():
    assert "pattern and some text" in devjobs.regex_test("")
    assert "compiles cleanly" in devjobs.regex_test(r"\d+")
    print("ok  regex_test: empty asks; pattern-only confirms compile")


def test_regex_registered_local():
    t = registry.get("regex_test")
    assert t is not None and not t.gated
    # Runnable without allow_gated (it's local/safe).
    assert "match" in registry.run("regex_test", r"a ||| aaa").lower()
    print("ok  regex_test registered local (ungated)")


# --- code_dispatch (gated heavy lane) ----------------------------------------
def test_code_dispatch_gated():
    try:
        registry.run("code_dispatch", "build X")
        assert False, "code_dispatch ran without allow_gated"
    except registry.ToolError:
        pass
    print("ok  code_dispatch is gated (no local-model spend)")


def test_code_dispatch_empty():
    assert "work on" in devjobs.code_dispatch("   ")
    print("ok  code_dispatch: empty task -> spoken prompt, no dispatch")


def test_code_dispatch_delegates_and_surfaces_refusal():
    from agents import dispatch as d
    orig = d.dispatch
    try:
        d.dispatch = lambda prompt, on_done, model=None: "Job started, sir."
        out = registry.run("code_dispatch", "refactor foo", allow_gated=True)
        assert "Job started" in out
        # Budget/key refusals from dispatch are surfaced verbatim.
        d.dispatch = lambda prompt, on_done, model=None: "That would exceed today's budget, sir."
        out = registry.run("code_dispatch", "refactor foo", allow_gated=True)
        assert "budget" in out
    finally:
        d.dispatch = orig
    print("ok  code_dispatch delegates to dispatch + surfaces spoken refusals")


def test_code_dispatch_pipeline_error():
    from agents import dispatch as d
    orig = d.dispatch
    try:
        def _boom(*a, **k):
            raise RuntimeError("cli missing")
        d.dispatch = _boom
        try:
            registry.run("code_dispatch", "x", allow_gated=True)
            assert False, "expected ToolError"
        except registry.ToolError as e:
            assert "couldn't start" in str(e)
    finally:
        d.dispatch = orig
    print("ok  code_dispatch: pipeline error -> ToolError, no traceback")


# --- skill <-> tool wiring ---------------------------------------------------
def test_dev_skill_wiring():
    bootstrap.register_all()
    disc = skill_registry.discover()
    dispatch_skills = ("coding-general", "debugging", "code-review", "testing",
                       "devops", "api-integration", "database", "tech-docs")
    for name in dispatch_skills:
        assert disc[name].tools == ("code_dispatch",), f"{name}: {disc[name].tools}"
    assert disc["regex"].tools == ("regex_test",)
    assert disc["web-scraping"].tools == ("browser_tab", "web_search")
    # shell is deliberately deferred (destructive scope) -> no backing tool.
    assert disc["shell"].tools == ()
    assert "DEFERRED" in disc["shell"].load()
    # All named tools resolve and the dispatch tool stays gated.
    for s in disc.values():
        if s.branch != "development":
            continue
        for tool in s.tools:
            assert registry.get(tool) is not None, f"{s.name}: {tool} missing"
    assert registry.get("code_dispatch").gated
    print("ok  dev skills wired; shell deferred; code_dispatch gated")


def test_regex_in_safe_tools():
    from brain import agent
    assert "regex_test" in agent._SAFE_TOOLS
    assert "code_dispatch" not in agent._SAFE_TOOLS  # gated, never local
    print("ok  regex_test in _SAFE_TOOLS; code_dispatch excluded")


_TESTS = [
    test_regex_match_and_groups,
    test_regex_no_match,
    test_regex_invalid_pattern,
    test_regex_empty_and_compile_only,
    test_regex_registered_local,
    test_code_dispatch_gated,
    test_code_dispatch_empty,
    test_code_dispatch_delegates_and_surfaces_refusal,
    test_code_dispatch_pipeline_error,
    test_dev_skill_wiring,
    test_regex_in_safe_tools,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} DEVELOPMENT-BATCH TESTS PASSED")
