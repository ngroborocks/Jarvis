"""
Productivity batch (remaining) tests — journaling + reminders + wiring.

Fully offline: the vault is pointed at a temp dir. Failure paths (empty, nothing
yet) tested explicitly. Run:
    python -m tests.test_skills_productivity2
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap, journaling, reminders  # noqa: F401
from skills import registry as skill_registry


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_prod2_")))


# --- journaling --------------------------------------------------------------
def test_journal_empty_then_roundtrip():
    _temp_vault()
    assert "empty" in journaling.journal_read()
    assert "What would you like" in journaling.journal_add("")
    assert "Added" in journaling.journal_add("felt good about the demo")
    journaling.journal_add("shipped batch 8")
    out = journaling.journal_read()
    assert "shipped batch 8" in out and "demo" in out
    print("ok  journaling: empty read, empty-add prompt, append+read")


def test_journal_survives_in_vault():
    # Written under the FORGET-protected vault root.
    _temp_vault()
    journaling.journal_add("durable entry")
    assert (vault.VAULT_DIR / "journal-entries.md").exists()
    print("ok  journaling: entry lives in the vault (FORGET-protected)")


# --- reminders ---------------------------------------------------------------
def test_reminders_empty_then_roundtrip():
    _temp_vault()
    assert "no reminders" in reminders.reminder_list().lower()
    assert "What should I remind" in reminders.reminder_add("")
    out = reminders.reminder_add("call the dentist tomorrow 9am")
    assert "Saved" in out and "can't yet alert" in out   # honest deferral
    lst = reminders.reminder_list()
    assert "call the dentist" in lst and "1 reminder" in lst
    print("ok  reminders: empty list, empty-add prompt, add says alert deferred")


# --- wiring ------------------------------------------------------------------
def test_prod_skill_wiring():
    bootstrap.register_all()
    disc = skill_registry.discover()
    assert disc["journaling"].tools == ("journal_add", "journal_read")
    assert disc["reminders"].tools == ("reminder_add", "reminder_list")
    assert disc["planning"].tools == ("task_add", "task_list")
    assert disc["focus"].tools == ()                     # timer deferred
    for t in ("journal_add", "journal_read", "reminder_add", "reminder_list"):
        tool = registry.get(t)
        assert tool is not None and not tool.gated
    # Append/read vault tools are safe for the local model.
    from brain import agent
    for t in ("journal_add", "journal_read", "reminder_add", "reminder_list"):
        assert t in agent._SAFE_TOOLS, f"{t} should be in _SAFE_TOOLS"
    assert "deferred" in disc["focus"].load().lower()
    assert "Deferred" in disc["reminders"].load()
    print("ok  productivity skills wired; focus + reminder-alerts deferred")


_TESTS = [
    test_journal_empty_then_roundtrip,
    test_journal_survives_in_vault,
    test_reminders_empty_then_roundtrip,
    test_prod_skill_wiring,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} PRODUCTIVITY-2 BATCH TESTS PASSED")
