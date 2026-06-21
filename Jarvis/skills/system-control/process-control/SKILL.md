---
name: process-control
description: List running processes by memory. (Kill = deferred.)
tools: process_list
---

# Process Control

List the heaviest running processes via `process_list` (psutil, read-only).

## Deferred: killing / renicing processes (destructive scope)

Terminating or renicing a process can lose unsaved work or destabilise the
machine — a **destructive scope**. It is NOT built unattended. When built it must
go behind the **confirm gate** (`tools/confirm.py`), register `gated=True`, stay
out of `_SAFE_TOOLS`, and refuse anything in the protected Jarvis process tree
(rule #8). For now this skill only READS.

## Failure modes (all spoken)
- `psutil` missing → explicit spoken line.
- No readable processes → "I couldn't read any processes, sir."

## TODO
- Confirm-gated `process_kill(name)` (needs Neil's sign-off).
