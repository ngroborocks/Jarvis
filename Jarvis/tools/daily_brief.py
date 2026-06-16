"""
Daily brief — the morning rollup (Phase 7 briefing, surfaced as a skill tool).

This does NOT reimplement anything: it reuses the existing briefing engine
(copilot/briefing.py), which composes every connected source in copilot/sources.py
— now including calendar, tasks, weather, and news (the catalog's rollup) plus
system/storage/learning/dispatch. Missing/opt-out sources are simply skipped.

The briefing is also voice-triggered ("morning briefing", "how's everything",
"status report") and can run on a schedule (JARVIS_BRIEFING_TIME). This tool
gives the local agent and the skill registry a single named entry point.

Ungated: read-only assembly. Any network sub-fetches (weather/news) only happen
for sources the user has explicitly opted into (WEATHER_LOCATION / NEWS_TOPICS).
"""

from tools import registry


def daily_brief() -> str:
    """Assemble and return the spoken daily rollup."""
    from copilot import briefing
    return briefing.briefing()


registry.register("daily_brief", daily_brief,
                  description="Morning rollup: calendar, tasks, weather, news and "
                              "system status composed into one spoken briefing.")
