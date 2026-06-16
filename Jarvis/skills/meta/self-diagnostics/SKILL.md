---
name: self-diagnostics
description: Health check: system, GPU, tools, local model.
tools: self_check
---

# Self Diagnostics

A health roll-up via `self_check` (`tools/meta.py`), REUSING `tools/sysinfo`
(CPU/GPU), the tool-registry count, and a local-model reachability probe
(`ollama.list()`). Read-only, in `_SAFE_TOOLS`.

## Failure modes (all spoken)
- Local model unreachable → an explicit "I can't reach the local model" heads-up
  (never silent). Each sub-check degrades independently.

## TODO
- Add STT/TTS round-trip and disk-space warnings to the roll-up.
