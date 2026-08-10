---
name: code-review
description: Review a diff or file for bugs and cleanups.
tools: code_dispatch
---

# Code Review

Dispatch a review of a branch/diff/file — correctness bugs plus
reuse/simplification cleanups — and get the findings back.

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
- Wire to the repo's own `/code-review` flow when run inside a git project.
