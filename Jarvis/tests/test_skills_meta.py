"""
Meta batch tests — the read-only introspection tools + skill wiring.

Offline; collaborators stubbed where they'd hit ollama/heavy modules. Run:
    python -m tests.test_skills_meta
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap, meta  # noqa: F401
from skills import registry as skill_registry


def test_skill_list_summary_and_search():
    bootstrap.register_all()
    out = meta.skill_list()
    assert "skills across" in out and "branches" in out
    hit = meta.skill_list("flashcard")
    assert "flashcards" in hit
    assert "don't have a skill matching" in meta.skill_list("zxqw-nope")
    print("ok  skill_list: summary, search hit, and no-match line")


def test_usage_report_composes():
    out = meta.usage_report()
    assert "tools are loaded" in out
    print("ok  usage_report: composes from thoughts + counts")


def test_self_check_model_flags():
    meta._ollama_reachable = lambda: False
    out = meta.self_check()
    assert "can't reach the local model" in out and "tools loaded" in out
    meta._ollama_reachable = lambda: True
    assert "Local model is up" in meta.self_check()
    print("ok  self_check: flags model down/up; never silent")


def test_dispatch_status_runs():
    out = meta.dispatch_status()
    assert isinstance(out, str) and out.strip()
    print("ok  dispatch_status: returns a non-empty spoken line")


def test_vault_review_empty_and_populated():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_meta_")))
    assert "empty" in meta.vault_review()
    vault.capture("a scratch thought", tags=["raw"])
    out = meta.vault_review()
    assert "1 raw" in out and "raw notes" in out
    print("ok  vault_review: empty line, then counts recent captures")


def test_meta_tools_safe_and_wired():
    disc = skill_registry.discover()
    expect = {
        "dispatch-manager": ("dispatch_status",),
        "skill-manager": ("skill_list",),
        "usage-report": ("usage_report",),
        "self-diagnostics": ("self_check",),
        "memory-curator": ("vault_review", "vault_search", "vault_recall"),
    }
    for name, tools in expect.items():
        assert disc[name].tools == tools, f"{name}: {disc[name].tools}"
        for t in tools:
            assert registry.get(t) is not None, f"{name}: {t} missing"
    # routine-builder reuses the engine, no backing tool.
    assert disc["routine-builder"].tools == ()
    assert "routines/engine" in disc["routine-builder"].load()
    # The new meta tools are read-only -> in _SAFE_TOOLS, ungated.
    from brain import agent
    for t in ("dispatch_status", "skill_list", "usage_report", "self_check",
              "vault_review"):
        assert not registry.get(t).gated
        assert t in agent._SAFE_TOOLS
    # memory-curator's promote is deferred (write).
    assert "Deferred" in disc["memory-curator"].load()
    print("ok  meta skills wired; read-only tools safe; promote deferred")


_TESTS = [
    test_skill_list_summary_and_search,
    test_usage_report_composes,
    test_self_check_model_flags,
    test_dispatch_status_runs,
    test_vault_review_empty_and_populated,
    test_meta_tools_safe_and_wired,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} META-BATCH TESTS PASSED")
