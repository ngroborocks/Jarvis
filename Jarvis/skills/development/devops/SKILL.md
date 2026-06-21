---
name: devops
description: CI, deploy, containers, and environment chores.
tools: code_dispatch
---

# DevOps

CI pipelines, Dockerfiles, deploy scripts, environment setup — handed to a Claude
job that edits the relevant project, never the Jarvis repo (rule #8).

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
- Read-only "what would this deploy do" dry-run mode before any apply.
