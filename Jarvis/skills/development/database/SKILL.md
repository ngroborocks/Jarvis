---
name: database
description: Schema, queries, and migrations.
tools: code_dispatch
---

# Database

Design schema, write/optimize queries, draft migrations against a project's
database layer — via a Claude job. Destructive migrations are the job's own
concern and run in the target project, never here.

## Heavy lane (HYBRID design)

This is real coding/agent work, so it routes to the **smart lane**: a headless
Claude job via `tools/devjobs.py::code_dispatch`, which reuses
`agents/dispatch.py` (budget cap, rule-#8 workdir guard, and write-back of the
finished job to `vault/outputs/` are all already enforced there).

## Gating (rule #6 / account spend)

`code_dispatch` is `gated=True` and is **not** in `brain/agent._SAFE_TOOLS`, so
the local model can never spend the Claude budget on its own. It fires only via
the explicit **"Claude, …"** voice trigger (`_is_dispatch` in `voice/loop.py`),
which is the deliberate, account-touching action.

## Failure modes (all spoken, never silent)

- No budget left / no API key / workdir inside the project folder →
  `dispatch.dispatch` returns an explicit spoken refusal, surfaced verbatim.
- Empty task → "What would you like me to have Claude work on, sir?"
- Pipeline import/start failure → a spoken ToolError, never a traceback.

## TODO
- Confirm-gated guard before any migration that drops/alters data (in-job).
