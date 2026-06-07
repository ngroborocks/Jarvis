"""
Tools package (Phase 3).

Runtime capabilities Jarvis can invoke — browser (Playwright), OBS, gated web
search, app launchers — each isolated behind its own module. Everything is
registered in `registry.py`, which is the single chokepoint that enforces the
gating rules (CLAUDE.md rule #6: web search is never in the default toolset).

Phase 3A ships the registry + a few safe built-in actions so the routine engine
has something to drive. The external integrations (browser/obs/launch/websearch)
land in 3B/3C.
"""
