---
name: tasks
description: Capture, organize, and prioritize to-dos.
tools: task_add, task_list, task_done
---

# Tasks

A spoken to-do list kept in the vault as a single Obsidian checklist note,
`vault/tasks.md` (managed by `tools/tasks.py`).

## How it works

- **Add** — `task_add(text)`; a leading/trailing `!` = medium, `!!` = high
  priority (e.g. "call the bank !!").
- **List** — `task_list()` speaks open tasks, highest priority first. The number
  it reads each task as is the index `task_done` accepts.
- **Complete** — `task_done(spec)`:
  - **substring** match (case-insensitive, priority markers stripped) — one
    match completes it;
  - **index** form — "mark task 2 done" / a bare number completes that listed task;
  - **ambiguous** — if a substring matches several open tasks, Jarvis does NOT
    guess: it reads the candidates and asks which number.

## Voice triggers (deterministic fast-path in voice/loop.py)

- "add a task to call the bank", "new to-do water the plants"
- "list my tasks", "what are my tasks", "what's on my list"
- "mark task 2 done", "mark buy milk done", "complete water the plants"

## FORGET-ALL behavior

`vault/tasks.md` is inside the vault, which is FORGET-protected
(`memory/forget_guard.py`). **Tasks SURVIVE a FORGET-ALL** — it only wipes in-RAM
working memory, never the vault. Only a guarded PURGE could remove it. By design,
the to-do list is durable and outlives any single conversation.

## TODO

- Optional: due dates / reminders (hand off to the `reminders` skill).
- Optional: archive completed tasks out of the active list periodically.
