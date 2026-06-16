---
name: usage-report
description: Summarise today's activity and catalogue size.
tools: usage_report
---

# Usage Report

Summarise what Jarvis has done via `usage_report` (`tools/meta.py`), REUSING
`memory/thoughts.summarize_today` (per-turn telemetry) plus the skill/tool
counts. Read-only, in `_SAFE_TOOLS`. This is the signal the catalogue's
distillation TODOs point at ("decide distillation once usage data exists").

## Failure modes (all spoken)
- Nothing logged yet → an explicit "nothing to report" line.

## TODO
- Per-skill/per-tool call counts (needs a lightweight usage counter).
