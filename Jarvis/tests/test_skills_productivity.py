"""
Productivity batch tests — notes + tasks skills (vault-backed).

Pure-Python, no network, no Ollama. Run from the code dir:
    python -m tests.test_skills_productivity

Covers the three required conditions for this batch:
  - notes migration: legacy Documents file -> readable in the vault, .bak kept
  - task_done matching: single substring, multiple-match ambiguity, index form
  - plus vault round-trips, priority ordering, and skill<->tool wiring.

The vault is redirected to a temp dir (vault.set_root) and the legacy notes
path is redirected to a temp file, so the real vault and Neil's real notes file
are never touched.
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import notes, tasks, registry, bootstrap
from skills import registry as skill_registry


def _use_temp_vault() -> Path:
    root = Path(tempfile.mkdtemp(prefix="jarvis_prod_test_"))
    vault.set_root(root)
    return root


def _redirect_legacy_notes(content: str | None) -> Path:
    """Point the notes migration at a throwaway legacy file (never the real one)."""
    d = Path(tempfile.mkdtemp(prefix="jarvis_legacy_notes_"))
    legacy = d / "jarvis_notes.md"
    if content is not None:
        legacy.write_text(content, encoding="utf-8")
    notes.LEGACY_NOTES_FILE = legacy
    notes.LEGACY_BAK = legacy.with_suffix(legacy.suffix + ".bak")
    notes._migrated = False
    return legacy


# --- notes migration (condition #1) ------------------------------------------
def test_notes_migration_into_vault():
    _use_temp_vault()
    legacy = _redirect_legacy_notes(
        "- [2026-01-01 10:00] buy milk\n- [2026-01-02 09:00] call the dentist\n")
    imported = notes.migrate_documents_notes()
    assert imported is not None and imported.exists(), "migration produced no note"
    assert "note" in notes._tags_of(imported.read_text(encoding="utf-8")), \
        "migrated note not tagged 'note'"
    # The legacy content is now READABLE FROM THE VAULT.
    assert vault.search("buy milk"), "migrated note not findable in the vault"
    # Original preserved as .bak; original path gone.
    assert notes.LEGACY_BAK.exists(), ".bak not left in place"
    assert not legacy.exists(), "original legacy file was not moved aside"
    # Idempotent: re-running is a clean no-op now that the original is gone.
    notes._migrated = False
    assert notes.migrate_documents_notes() is None, "migration not idempotent"
    print("ok  notes migration -> vault, .bak kept, idempotent")


def test_notes_migration_noop_when_absent():
    _use_temp_vault()
    _redirect_legacy_notes(None)        # no file written
    assert notes.migrate_documents_notes() is None
    print("ok  notes migration no-ops cleanly when file absent")


def test_note_add_read_roundtrip():
    _use_temp_vault()
    _redirect_legacy_notes(None)        # nothing to migrate
    notes._note_add("remember to charge the headset")
    raws = list(vault.raw_dir().glob("*.md"))
    assert any("remember to charge" in p.read_text(encoding="utf-8") for p in raws), \
        "note not captured into vault/raw/"
    assert "remember to charge" in notes._note_read()
    print("ok  note_add/note_read round-trip through the vault")


# --- tasks: add / list / priority --------------------------------------------
def test_task_add_list_priority_order():
    _use_temp_vault()
    tasks._task_add("buy milk")
    tasks._task_add("call the bank !!")
    tasks._task_add("water the plants !")
    out = tasks._task_list()
    # high priority first, then medium, then normal
    assert out.index("call the bank") < out.index("water the plants") < out.index("buy milk")
    assert "1, call the bank" in out
    print("ok  task_add + task_list (priority-ordered)")


# --- tasks: task_done matching (condition #2) --------------------------------
def test_task_done_substring_single():
    _use_temp_vault()
    tasks._task_add("buy milk")
    tasks._task_add("call the bank")
    r = tasks._task_done("BUY milk")        # case-insensitive substring
    assert "Marked done" in r and "buy milk" in r
    assert "buy milk" not in tasks._task_list()
    assert "call the bank" in tasks._task_list()
    print("ok  task_done single substring match")


def test_task_done_ambiguous_asks():
    _use_temp_vault()
    tasks._task_add("write the report")
    tasks._task_add("send the report")
    r = tasks._task_done("report")
    assert "which" in r.lower(), "ambiguous match did not ask which"
    assert "write the report" in r and "send the report" in r
    # NOTHING marked — both still open
    lst = tasks._task_list()
    assert "write the report" in lst and "send the report" in lst
    print("ok  task_done multiple-match ambiguity asks, marks nothing")


def test_task_done_index_form():
    _use_temp_vault()
    tasks._task_add("alpha")
    tasks._task_add("bravo !!")             # high -> listed first (index 1)
    tasks._task_add("charlie")
    # display order: 1 bravo, 2 alpha, 3 charlie
    r = tasks._task_done("mark task 2 done")
    assert "alpha" in r and "task 2" in r
    lst = tasks._task_list()
    assert "alpha" not in lst and "bravo" in lst and "charlie" in lst
    print("ok  task_done index form ('mark task 2 done')")


def test_task_done_bare_number_and_miss():
    _use_temp_vault()
    tasks._task_add("one")
    tasks._task_add("two")
    assert "two" in tasks._task_done("2")   # bare number = index
    assert "two" not in tasks._task_list()
    miss = tasks._task_done("nonexistent xyz")
    assert "don't see" in miss.lower() or "do not see" in miss.lower()
    print("ok  task_done bare-number index + no-match path")


# --- skill <-> tool wiring ---------------------------------------------------
def test_skill_tools_registered():
    bootstrap.register_all()
    discovered = skill_registry.discover()
    for name in ("notes", "tasks"):
        s = discovered[name]
        assert s.tools, f"{name} SKILL.md has no tools: frontmatter"
        for tool in s.tools:
            assert registry.get(tool) is not None, \
                f"{name} names unregistered tool {tool!r}"
    print("ok  notes/tasks SKILL.md tools: are all registered")


_TESTS = [
    test_notes_migration_into_vault,
    test_notes_migration_noop_when_absent,
    test_note_add_read_roundtrip,
    test_task_add_list_priority_order,
    test_task_done_substring_single,
    test_task_done_ambiguous_asks,
    test_task_done_index_form,
    test_task_done_bare_number_and_miss,
    test_skill_tools_registered,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} PRODUCTIVITY-BATCH TESTS PASSED")
