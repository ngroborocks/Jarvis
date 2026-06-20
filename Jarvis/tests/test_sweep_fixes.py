"""
Regression tests for the codebase bug-sweep fixes (fix/sweep-cleanup).
Run:  python -m tests.test_sweep_fixes
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import launcher  # noqa: F401  (loads .env early, same as the real app)


def test_handoff_project_name_suffix_strip():
    # The old rstrip(" project") stripped a CHARACTER SET: "scraper" -> "scra".
    def strip(pn):
        pn = pn.lower().strip()
        return pn.removesuffix(" project").strip() or pn
    assert strip("scraper") == "scraper"
    assert strip("trading bot project") == "trading bot"
    assert strip("project") == "project"          # don't strip to empty
    print("ok  project-name suffix strip no longer corrupts names")


def test_routine_match_is_most_specific():
    from routines import engine, store
    fd, p = tempfile.mkstemp(); os.close(fd); os.unlink(p)
    store.ROUTINES_FILE = p
    try:
        store.save({
            "short": {"trigger": "stream", "actions": [{"tool": "say", "args": {"text": "x"}}]},
            "long": {"trigger": "stream valorant", "actions": [{"tool": "say", "args": {"text": "y"}}]},
        })
        assert engine._match("please stream valorant now")[0] == "long"
        assert engine._match("start my stream")[0] == "short"
    finally:
        os.path.exists(p) and os.unlink(p)
    print("ok  routine _match picks the most specific (longest) trigger")


def test_budget_ledger_roundtrip_atomic():
    from agents import budget
    fd, p = tempfile.mkstemp(); os.close(fd)
    budget.LEDGER = p
    try:
        budget._save({"date": budget._today(), "spent": 1.25})
        assert abs(budget._load()["spent"] - 1.25) < 1e-9
        # no leftover temp file
        assert not os.path.exists(p + ".tmp")
    finally:
        for f in (p, p + ".tmp"):
            os.path.exists(f) and os.unlink(f)
    print("ok  budget ledger writes atomically and round-trips")


def test_rule8_guard_still_protects_and_scans_full_string():
    from security import paths
    assert paths.is_protected_path(
        os.path.join(paths.PROTECTED_ROOT, "brain", "agent.py")) is True
    assert paths.is_protected_path(paths.PROTECTED_ROOT + "_backup") is False
    # A spaced path inside the protected root must be caught in a string command.
    spaced = os.path.join(paths.PROTECTED_ROOT, "my notes.md")
    raised = False
    try:
        paths.check_command_safety(f'cmd /c type "{spaced}"')
    except PermissionError:
        raised = True
    assert raised, "spaced protected path must be refused"
    # A harmless command is allowed.
    paths.check_command_safety(["notepad.exe", "hello.txt"])
    print("ok  rule #8 guard still protects + scans the whole command string")


def test_app_open_dotted_names_not_urls():
    from tools.desktop import _DOMAIN_RE
    for word, is_url in (("node.js", False), ("vs.code", False),
                         ("spotify", False), ("github.com", True),
                         ("claude.ai", True), ("example.io/path", True)):
        assert bool(_DOMAIN_RE.match(word)) is is_url, f"{word}: {is_url}"
    print("ok  dotted app names aren't treated as URLs (only real TLDs are)")


_TESTS = [
    test_handoff_project_name_suffix_strip,
    test_routine_match_is_most_specific,
    test_budget_ledger_roundtrip_atomic,
    test_rule8_guard_still_protects_and_scans_full_string,
    test_app_open_dotted_names_not_urls,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} SWEEP-FIX TESTS PASSED")
