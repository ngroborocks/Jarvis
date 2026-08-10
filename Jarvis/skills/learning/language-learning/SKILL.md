---
name: language-learning
description: Practice a language: translate, drill, quiz.
tools: translate, flashcard_add
---

# Language Learning

Practice a language by REUSING existing tools — no new engine:
- `translate` (local model) for words/phrases both directions.
- `flashcard_add` to bank vocabulary as `term :: meaning` cards, reviewed via
  `flashcard_quiz`.
- The smart lane runs conversational drills and corrects Neil.

## Gating / failure modes (all spoken)
- `translate` is local (explicit trigger); flashcards are vault-backed. Each
  degrades to a spoken line — no silent failures.

## TODO
- Track a per-language deck and a daily practice streak (needs a clock).
