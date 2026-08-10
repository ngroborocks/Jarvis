---
name: tutor
description: Teach a topic interactively, step by step.
tools: vault_recall
---

# Tutor

Walk Neil through a topic interactively — explain, check understanding, adjust.
The teaching loop is the **smart lane**; for a topic Jarvis has learned, it does
RAG over the local store (`researcher.answer`) and the vault (`vault_recall`) so
answers are grounded. Pairs with `flashcards` (turn a lesson into cards) and
`skill-tracker` (log progress).

## Failure modes (all spoken)
- Model/topic unavailable → an explicit spoken line; never a traceback.

## TODO
- Generate a short quiz from the session and push it into the flashcard deck.
