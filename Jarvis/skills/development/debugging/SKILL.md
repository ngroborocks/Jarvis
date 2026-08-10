---
name: debugging
description: Diagnose errors and propose fixes from a stack trace or repro.
tools: code_dispatch
---

# Debugging

Hand Claude a failing repro, stack trace, or "X is broken" and have it isolate
the cause and draft a fix against the project folder.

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
- Auto-attach the latest relevant log/journal excerpt to the dispatched prompt.
