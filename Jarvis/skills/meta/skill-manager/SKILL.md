---
name: skill-manager
description: List and search the skill catalogue.
tools: skill_list
---

# Skill Manager

Answer "what can you do?" via `skill_list` (`tools/meta.py`), reading
`skills/registry.py`. With no argument it summarises branches + counts; with a
query it searches names/descriptions/branches. Read-only, in `_SAFE_TOOLS`.

## Failure modes (all spoken)
- No catalogue / no match → an explicit spoken line, never silent.

## TODO
- Enable/disable a skill at runtime (a state change → confirm-gated).
