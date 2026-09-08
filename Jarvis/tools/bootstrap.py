"""
Tool bootstrap (Phase 3B/3C).

Importing these modules runs their registry.register(...) calls (the heavy deps —
Playwright, obs-websocket — are imported lazily INSIDE each tool, so importing the
modules here is cheap and never fails on a missing optional package). The
Supervisor calls register_all() once at startup.

register_all() is best-effort per module so one broken import can't take down the
rest of the toolset.
"""

from tools import registry


def register_all() -> list[str]:
    """Import + register every external tool. Returns the final tool name list."""
    for mod in ("tools.launch", "tools.obs", "tools.browser",
                "tools.ai_search", "tools.websearch", "tools.streaming",
                "tools.files", "tools.file_index", "tools.inbox",
                "tools.screen", "tools.screen_control", "tools.screen_locate",
                "tools.input_inject",
                "tools.desktop", "tools.notes", "tools.vault_tools",
                "tools.tasks", "tools.weather", "tools.news",
                "tools.daily_brief", "tools.gmail", "tools.gcal",
                "tools.devjobs", "tools.sysinfo", "tools.clipboard",
                "tools.translate", "tools.transcribe", "tools.summarize_url",
                "tools.journaling", "tools.reminders", "tools.flashcards",
                "tools.meta", "tools.contacts", "tools.calculate",
                "tools.netinfo"):
        try:
            __import__(mod)
        except Exception as e:                  # never let one bad module block others
            print(f"[tools] failed to register {mod}: {e}")
    return registry.names()
