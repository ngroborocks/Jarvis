"""
Co-pilot data sources (Phase 7).

Each source is a small read-only collector registered with @source(name).
HARD RULES (CLAUDE.md Phase 7): read-only by default; a missing key/package
means the source reports connected=False and the briefing simply skips it —
one broken integration can never break the rest (every collector runs inside
a try in collect_all).

A collector returns a dict:
  {"connected": bool, "summary": str, "details": [str, ...], "alerts": [str, ...]}
summary: one spoken-friendly sentence. alerts: things worth flagging today.

Currently live (no keys needed): system, storage, learning, dispatch, jobs.
Keyed integrations (Discord/Spotify/Steam/Gmail/Calendar/business metrics)
plug in by adding a collector here — the briefing engine needs no changes.
"""

import os
import shutil
import time

_SOURCES: dict[str, callable] = {}


def source(name: str):
    def deco(fn):
        _SOURCES[name] = fn
        return fn
    return deco


def _na(reason: str) -> dict:
    return {"connected": False, "summary": reason, "details": [], "alerts": []}


# --------------------------------------------------------------------------- #
# Live sources                                                                  #
# --------------------------------------------------------------------------- #

@source("system")
def _system() -> dict:
    try:
        from ui import sysstats
        s = sysstats.stats()
        if s["cpu_pct"] is None:
            time.sleep(1.2)               # poller warm-up on first call
            s = sysstats.stats()
        parts, alerts = [], []
        if s["cpu_pct"] is not None:
            parts.append(f"CPU at {s['cpu_pct']:.0f} percent")
            if s["cpu_pct"] > 85:
                alerts.append("CPU is running hot — something is eating cycles.")
        if s["ram_pct"] is not None:
            parts.append(f"memory at {s['ram_pct']:.0f} percent")
            if s["ram_pct"] > 90:
                alerts.append("RAM is nearly full.")
        if s["gpu_temp"] is not None:
            parts.append(f"GPU {s['gpu_temp']} degrees")
            if s["gpu_temp"] > 83:
                alerts.append("GPU temperature is high.")
        top = s.get("top_procs") or []
        details = [f"{n} {c}%" for n, c in top[:3]]
        return {"connected": True,
                "summary": "System: " + ", ".join(parts) + "." if parts
                else "System stats warming up.",
                "details": details, "alerts": alerts}
    except Exception as e:
        return _na(f"system stats unavailable ({e})")


@source("storage")
def _storage() -> dict:
    try:
        total, used, free = shutil.disk_usage(os.path.expanduser("~"))
        free_gb = free / 1e9
        pct = used / total * 100
        alerts = ["Disk space is getting tight."] if free_gb < 30 else []
        return {"connected": True,
                "summary": f"Storage: {free_gb:.0f} gigabytes free "
                           f"({pct:.0f} percent used).",
                "details": [], "alerts": alerts}
    except Exception as e:
        return _na(f"storage unavailable ({e})")


@source("learning")
def _learning() -> dict:
    try:
        from learning import store
        topics = store.list_topics()
        if not topics:
            return {"connected": True, "summary": "", "details": [], "alerts": []}
        bits = []
        for t in topics:
            meta = store.load_meta(t) or {}
            tag = {"complete": "done", "paused": "paused"}.get(
                meta.get("status"), f"{meta.get('progress_pct', 0)} percent")
            bits.append(f"{t} ({tag})")
        return {"connected": True,
                "summary": "Studies: " + ", ".join(bits) + ".",
                "details": [], "alerts": []}
    except Exception as e:
        return _na(f"learning store unavailable ({e})")


@source("dispatch")
def _dispatch() -> dict:
    try:
        from agents import budget, config
        spent = budget.spent_today()
        return {"connected": True,
                "summary": f"Agent budget: {spent:.2f} of "
                           f"{config.BUDGET_USD:.2f} dollars used today.",
                "details": [],
                "alerts": (["Agent budget nearly exhausted."]
                           if budget.remaining() < config.BUDGET_USD * 0.2
                           else [])}
    except Exception as e:
        return _na(f"dispatch unavailable ({e})")


@source("jobs")
def _jobs() -> dict:
    """Recent output in the dispatch sandbox (~\\jarvis_jobs)."""
    try:
        from agents import config
        d = config.CLAUDE_WORKDIR
        if not os.path.isdir(d):
            return {"connected": True, "summary": "", "details": [], "alerts": []}
        cutoff = time.time() - 24 * 3600
        fresh = [f for f in os.listdir(d)
                 if os.path.getmtime(os.path.join(d, f)) > cutoff]
        return {"connected": True,
                "summary": (f"{len(fresh)} file{'s' if len(fresh) != 1 else ''} "
                            f"touched in the job sandbox in the last day."
                            if fresh else ""),
                "details": fresh[:5], "alerts": []}
    except Exception as e:
        return _na(f"jobs dir unavailable ({e})")


# --------------------------------------------------------------------------- #
# Keyed integrations — stubs that report cleanly until keys are added          #
# --------------------------------------------------------------------------- #

@source("calendar")
def _calendar() -> dict:
    try:
        from copilot import google_workspace as gw
        if not gw.connected():
            return _na("calendar not connected")
        return {"connected": True, "summary": gw.calendar_today(),
                "details": [], "alerts": []}
    except Exception as e:
        return _na(f"calendar unavailable ({e})")


@source("email")
def _email() -> dict:
    try:
        from copilot import google_workspace as gw
        if not gw.connected():
            return _na("email not connected")
        return {"connected": True, "summary": gw.email_summary(),
                "details": [], "alerts": []}
    except Exception as e:
        return _na(f"email unavailable ({e})")


@source("spotify")
def _spotify() -> dict:
    if not (os.getenv("SPOTIFY_CLIENT_ID") and os.getenv("SPOTIFY_CLIENT_SECRET")):
        return _na("spotify not connected")
    return _na("spotify keys set but integration not built yet")


@source("steam")
def _steam() -> dict:
    if not os.getenv("STEAM_API_KEY"):
        return _na("steam not connected")
    return _na("steam key set but integration not built yet")


@source("tasks")
def _tasks() -> dict:
    """Open to-dos from the vault (vault/tasks.md). Local, always available."""
    try:
        from tools import tasks as tasks_tool
        opens = tasks_tool._open_sorted()
        if not opens:
            return {"connected": True, "summary": "", "details": [], "alerts": []}
        top = "; ".join(t["text"] for t in opens[:3])
        alerts = [f"High-priority task: {t['text']}"
                  for t in opens if t["priority"] == 2][:2]
        return {"connected": True,
                "summary": f"Tasks: {len(opens)} open"
                           + (f", top: {top}." if top else "."),
                "details": [t["text"] for t in opens[:5]],
                "alerts": alerts}
    except Exception as e:
        return _na(f"tasks unavailable ({e})")


@source("weather")
def _weather() -> dict:
    """Opt-in: only fetches when WEATHER_LOCATION is set, so the always-on
    briefing makes no surprise network calls. Reuses tools/weather.py."""
    loc = os.getenv("WEATHER_LOCATION", "").strip()
    if not loc:
        return _na("weather not configured (set WEATHER_LOCATION)")
    try:
        from tools import weather as weather_tool
        return {"connected": True, "summary": weather_tool.get_weather(loc),
                "details": [], "alerts": []}
    except Exception as e:
        return _na(f"weather unavailable ({e})")


@source("news")
def _news() -> dict:
    """Opt-in: only fetches when NEWS_TOPICS is set. Reuses tools/news.py."""
    topics = [t.strip() for t in os.getenv("NEWS_TOPICS", "").split(",") if t.strip()]
    if not topics:
        return _na("news not configured (set NEWS_TOPICS)")
    try:
        from tools import news as news_tool
        bits = [news_tool.get_news(t) for t in topics[:2]]
        return {"connected": True, "summary": " ".join(bits),
                "details": [], "alerts": []}
    except Exception as e:
        return _na(f"news unavailable ({e})")


def collect_all() -> dict[str, dict]:
    """Run every collector, each isolated — one failure never spreads."""
    out = {}
    for name, fn in _SOURCES.items():
        try:
            out[name] = fn()
        except Exception as e:
            out[name] = _na(f"{name} collector crashed ({e})")
    return out
