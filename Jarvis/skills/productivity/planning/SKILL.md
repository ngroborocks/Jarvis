---
name: planning
description: Turn goals into an ordered plan and tasks.
tools: task_add, task_list
---

# Planning

Turn a goal ("plan my launch day") into an ordered plan, and capture the steps as
to-dos by REUSING the `tasks` tools (`task_add`/`task_list`) — no new store. The
reasoning (sequencing, priorities) is the **brain/smart lane**; for on-screen
execution of a compound goal, the step-planner (`brain/planner.py`) and task board
already exist.

## How it's handled
- Smart lane drafts the plan; `task_add` records each step (with `!`/`!!`
  priority); `task_list` reads it back in priority order.

## Failure modes (all spoken)
- Inherited from `tasks` — empty/duplicate handling is explicit and spoken.

## TODO
- One-shot "break this goal into tasks" that batches `task_add` calls.
