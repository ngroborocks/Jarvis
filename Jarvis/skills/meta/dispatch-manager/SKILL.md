---
name: dispatch-manager
description: Report on Claude jobs, the task board, and budget.
tools: dispatch_status
---

# Dispatch Manager

Report the state of the heavy lane via `dispatch_status` (`tools/meta.py`), which
REUSES `agents/dispatch.status_text`, `agents/taskboard.board_text`, and
`agents/budget`. Read-only, in `_SAFE_TOOLS`.

## Failure modes (all spoken)
- Any source unavailable is skipped; if all are, an explicit "can't read the
  dispatch state" line — never a silent empty or a traceback.

## TODO
- Cancel/retry a job by id (a control action → confirm-gated; needs sign-off).
