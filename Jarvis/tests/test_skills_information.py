"""
Information batch tests — news, weather, daily-brief.

Pure-Python, NO network: the HTTP fetchers are monkeypatched, so weather/news
formatting, gating, location/topic resolution, and the daily-brief composition
are all exercised offline. Run from the code dir:
    python -m tests.test_skills_information
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap, weather, news, tasks, daily_brief  # noqa: F401
from copilot import sources, briefing
from skills import registry as skill_registry


def _use_temp_vault() -> Path:
    root = Path(tempfile.mkdtemp(prefix="jarvis_info_test_"))
    vault.set_root(root)
    return root


_FAKE_FORECAST = {
    "current_weather": {"temperature": 12.3, "windspeed": 8.0, "weathercode": 3},
    "daily": {"temperature_2m_max": [15.0], "temperature_2m_min": [7.0],
              "precipitation_probability_max": [40]},
}


# --- weather -----------------------------------------------------------------
def test_weather_format():
    out = weather._format("London, England", _FAKE_FORECAST)
    assert "overcast" in out          # weathercode 3
    assert "12 degrees" in out
    assert "high 15" in out and "low 7" in out
    assert "40 percent" in out
    print("ok  weather formatting (WMO code + high/low + rain)")


def test_weather_gated():
    # Gated: refused without explicit opt-in.
    try:
        registry.run("weather", "London")
        assert False, "weather ran without allow_gated"
    except registry.ToolError:
        pass
    # With opt-in + patched network it works.
    weather._geocode = lambda place: {"lat": 51.5, "lon": -0.1, "label": "London"}
    weather._fetch = lambda lat, lon: _FAKE_FORECAST
    out = registry.run("weather", "London", allow_gated=True)
    assert "London" in out and "overcast" in out
    print("ok  weather is gated; runs via explicit opt-in")


def test_weather_location_resolution():
    weather._geocode = lambda place: {"lat": 0, "lon": 0, "label": place}
    weather._fetch = lambda lat, lon: _FAKE_FORECAST
    os.environ["WEATHER_LOCATION"] = "Paris"
    try:
        out = weather.get_weather("")           # falls back to env default
        assert "Paris" in out
    finally:
        os.environ.pop("WEATHER_LOCATION", None)
    # No arg and no env -> asks, makes no call.
    assert "Where" in weather.get_weather("")
    print("ok  weather location resolution (arg/env/ask)")


# --- news --------------------------------------------------------------------
def test_news_gated_and_topic():
    news._fetch_headlines = lambda topic: f"three things about {topic or 'the world'}"
    # Gated.
    try:
        registry.run("news", "bitcoin")
        assert False, "news ran without allow_gated"
    except registry.ToolError:
        pass
    out = registry.run("news", "bitcoin", allow_gated=True)
    assert "bitcoin" in out
    # Topic default from NEWS_TOPICS.
    os.environ["NEWS_TOPICS"] = "technology, markets"
    try:
        out = news.get_news("")
        assert "technology" in out
    finally:
        os.environ.pop("NEWS_TOPICS", None)
    print("ok  news is gated; topic resolution (arg/env)")


# --- briefing sources (daily-brief) ------------------------------------------
def test_tasks_source_reads_vault():
    _use_temp_vault()
    tasks._task_add("buy milk")
    tasks._task_add("call the bank !!")
    r = sources._tasks()
    assert r["connected"] and "2 open" in r["summary"]
    assert any("call the bank" in a for a in r["alerts"]), "high-prio task not alerted"
    print("ok  tasks source reflects vault/tasks.md")


def test_weather_news_sources_opt_in():
    # Off by default (no surprise network in the always-on briefing).
    os.environ.pop("WEATHER_LOCATION", None)
    os.environ.pop("NEWS_TOPICS", None)
    assert sources._weather()["connected"] is False
    assert sources._news()["connected"] is False
    # On when opted in (patched fetchers — no real network).
    weather.get_weather = lambda loc=None: "fake weather line"
    news.get_news = lambda topic=None: f"fake news on {topic}"
    os.environ["WEATHER_LOCATION"] = "London"
    os.environ["NEWS_TOPICS"] = "tech"
    try:
        assert "fake weather" in sources._weather()["summary"]
        assert "fake news" in sources._news()["summary"]
    finally:
        os.environ.pop("WEATHER_LOCATION", None)
        os.environ.pop("NEWS_TOPICS", None)
    print("ok  weather/news briefing sources are opt-in")


def test_daily_brief_composes():
    briefing._llm_polish = lambda raw: raw          # no Ollama
    sources.collect_all = lambda: {                 # deterministic, offline
        "tasks": {"connected": True,
                  "summary": "Tasks: 2 open, top: call the bank; buy milk.",
                  "details": [], "alerts": ["High-priority task: call the bank"]},
        "weather": {"connected": False, "summary": "", "details": [], "alerts": []},
    }
    out = registry.run("daily_brief")
    assert "Tasks: 2 open" in out
    assert "call the bank" in out
    print("ok  daily_brief composes the briefing from sources")


# --- skill <-> tool wiring ---------------------------------------------------
def test_skill_tools_registered():
    bootstrap.register_all()
    disc = skill_registry.discover()
    for name, expected in (("news", ("news",)),
                           ("weather", ("weather",)),
                           ("daily-brief", ("daily_brief",))):
        s = disc[name]
        assert s.tools == expected, f"{name} tools: {s.tools}"
        for tool in s.tools:
            assert registry.get(tool) is not None, f"{name} tool {tool!r} unregistered"
    print("ok  news/weather/daily-brief SKILL.md tools: registered")


_TESTS = [
    test_weather_format,
    test_weather_gated,
    test_weather_location_resolution,
    test_news_gated_and_topic,
    test_tasks_source_reads_vault,
    test_weather_news_sources_opt_in,
    test_daily_brief_composes,
    test_skill_tools_registered,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} INFORMATION-BATCH TESTS PASSED")
