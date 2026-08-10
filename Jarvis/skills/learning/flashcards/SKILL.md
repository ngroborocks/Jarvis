---
name: flashcards
description: Build and review a flashcard deck.
tools: flashcard_add, flashcard_quiz
---

# Flashcards

A review deck in the vault (`vault/flashcards.md`) via `tools/flashcards.py`.

## How it works
- `flashcard_add(spec)` — add a card; spec is `question :: answer`
  (`|||`, ` - `, or a trailing `?` also accepted).
- `flashcard_quiz()` — draw a random card to review (question, then answer).

## FORGET-ALL behavior
In the FORGET-protected vault → the deck **survives FORGET-ALL**. Append/review
only — never deletes.

## Failure modes (all spoken, never silent)
- Empty / one-sided spec → asks for both sides with an example.
- Empty deck on quiz → tells Neil to add one. I/O error → spoken ToolError.

## TODO
- Spaced-repetition scheduling (track last-seen / due) — needs a clock.
