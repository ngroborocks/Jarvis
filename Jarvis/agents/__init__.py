"""
Agent dispatch (Phase 2).

Wires the always-on local brain to heavy, on-demand Claude Code headless jobs
(CLAUDE.md: HYBRID — local model is always-on; big coding tasks are dispatched
to Claude Code / Claude Agent SDK running headless on this machine).

Modules:
  config    — secrets + tunables loaded from .env at runtime
  budget    — daily USD spend ledger + cap enforcement (runaway-job brake)
  notify    — notify-on-done: desktop toast + optional phone push (ntfy)
  dispatch  — fire a headless `claude -p` job on a background thread
"""
