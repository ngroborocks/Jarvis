"""
Learning batch tests — flashcards + skill wiring.

Offline; vault pointed at a temp dir. Failure paths (empty, one-sided, empty
deck) tested explicitly. Run:
    python -m tests.test_skills_learning
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap, flashcards  # noqa: F401
from skills import registry as skill_registry


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_learn_")))


def test_flashcard_empty_deck():
    _temp_vault()
    assert "empty" in flashcards.flashcard_quiz()
    print("ok  flashcards: empty deck -> spoken line (never silent)")


def test_flashcard_add_validation():
    _temp_vault()
    assert "question and answer" in flashcards.flashcard_add("")
    assert "both sides" in flashcards.flashcard_add("just a question")
    print("ok  flashcards: empty + one-sided spec -> spoken prompt")


def test_flashcard_roundtrip():
    _temp_vault()
    assert "added" in flashcards.flashcard_add("capital of France :: Paris").lower()
    flashcards.flashcard_add("2 plus 2 ? 4")          # '?' separator form
    out = flashcards.flashcard_quiz()
    assert "deck" in out and ("Paris" in out or "4" in out)
    assert len(flashcards._cards()) == 2
    print("ok  flashcards: add (two spec forms) + quiz draws a card")


def test_learning_skill_wiring():
    bootstrap.register_all()
    disc = skill_registry.discover()
    assert disc["flashcards"].tools == ("flashcard_add", "flashcard_quiz")
    assert disc["language-learning"].tools == ("translate", "flashcard_add")
    assert disc["skill-tracker"].tools == ("journal_add", "vault_recall")
    assert disc["explainer"].tools == ("vault_recall",)
    assert disc["tutor"].tools == ("vault_recall",)
    # Every named tool resolves.
    for s in disc.values():
        if s.branch != "learning":
            continue
        for t in s.tools:
            assert registry.get(t) is not None, f"{s.name}: {t} missing"
    from brain import agent
    for t in ("flashcard_add", "flashcard_quiz"):
        assert t in agent._SAFE_TOOLS
    print("ok  learning skills wired; flashcards in _SAFE_TOOLS")


_TESTS = [
    test_flashcard_empty_deck,
    test_flashcard_add_validation,
    test_flashcard_roundtrip,
    test_learning_skill_wiring,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} LEARNING-BATCH TESTS PASSED")
