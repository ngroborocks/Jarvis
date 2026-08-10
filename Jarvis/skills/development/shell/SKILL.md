---
name: shell
description: Run shell commands. (DEFERRED — destructive scope.)
---

# Shell

Run shell/PowerShell commands on Neil's machine.

## Status: DEFERRED — confirm-gated write/destructive scope

Executing arbitrary shell commands is a **destructive scope** (it can delete,
overwrite, or exfiltrate). Per the batch rules this is **not built unattended**.
It is flagged here as a confirm-gated TODO for a deliberate, reviewed build.

When built, it MUST:
- Route every command through `security/paths.check_command_safety()` and refuse
  anything touching the protected Jarvis folder (rule #8).
- Use the existing **confirm gate** (`tools/confirm.py`) before running anything
  that writes/deletes/sends — read-only inspection commands may stay autonomous.
- Register `gated=True`, stay out of `_SAFE_TOOLS`, and run only via an explicit
  trigger.

Until then, Jarvis does NOT execute shell commands; coding tasks that need a
shell go through the sandboxed Claude job (`code_dispatch`), which runs OUTSIDE
the Jarvis folder.

## TODO
- Build the confirm-gated, safety-checked shell runner (needs Neil's sign-off).
