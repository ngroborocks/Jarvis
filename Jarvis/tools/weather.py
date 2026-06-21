"""
Weather — current conditions + short forecast (Phase 3 information lane).

Backend: Open-Meteo — free and **keyless** (no API key, stdlib urllib only), so
it adds no dependency and needs no secret. Two calls: geocode a place name to
coordinates, then fetch the current weather + today's high/low and rain chance.

GATED (rule #6 / batch rule: external/network calls go through the gate). It is
registered with gated=True and is reachable only via an explicit trigger — the
voice loop's "what's the weather…" fast-path sets allow_gated=True, exactly like
web_search. The daily-brief uses the same fetch through an OPT-IN source
(WEATHER_LOCATION) so the always-on briefing makes no surprise network calls.

Location resolution: explicit argument first, else the WEATHER_LOCATION env var.
"""

import json
import os
import urllib.parse
import urllib.request

from tools import registry

_GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST = "https://api.open-meteo.com/v1/forecast"

# WMO weather interpretation codes -> spoken description.
_WMO = {
    0: "clear", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "freezing fog", 51: "light drizzle", 53: "drizzle",
    55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain",
    67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow",
    77: "snow grains", 80: "light showers", 81: "showers", 82: "violent showers",
    85: "snow showers", 86: "heavy snow showers", 95: "thunderstorms",
    96: "thunderstorms with hail", 99: "severe thunderstorms with hail",
}


def _http_json(url: str, params: dict) -> dict:
    full = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(full, headers={"User-Agent": "Jarvis/1.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def _geocode(place: str) -> dict | None:
    """Resolve a place name to {lat, lon, label} via Open-Meteo geocoding."""
    data = _http_json(_GEOCODE, {"name": place, "count": 1, "language": "en"})
    results = data.get("results") or []
    if not results:
        return None
    r = results[0]
    label = ", ".join(p for p in (r.get("name"), r.get("admin1"),
                                  r.get("country")) if p)
    return {"lat": r["latitude"], "lon": r["longitude"], "label": label}


def _fetch(lat: float, lon: float) -> dict:
    """Current weather + today's high/low + rain chance."""
    return _http_json(_FORECAST, {
        "latitude": lat, "longitude": lon,
        "current_weather": "true",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "auto", "forecast_days": 1,
    })


def _describe(code: int) -> str:
    return _WMO.get(int(code), "unsettled")


def _format(label: str, data: dict) -> str:
    """Build the spoken weather line from an Open-Meteo forecast payload."""
    cur = data.get("current_weather") or {}
    daily = data.get("daily") or {}
    temp = cur.get("temperature")
    cond = _describe(cur.get("weathercode", -1))
    wind = cur.get("windspeed")
    parts = [f"In {label}, it's {cond}"]
    if temp is not None:
        parts[0] += f" and {round(temp)} degrees"
    hi = (daily.get("temperature_2m_max") or [None])[0]
    lo = (daily.get("temperature_2m_min") or [None])[0]
    if hi is not None and lo is not None:
        parts.append(f"high {round(hi)}, low {round(lo)}")
    rain = (daily.get("precipitation_probability_max") or [None])[0]
    if rain is not None:
        parts.append(f"{round(rain)} percent chance of precipitation")
    if wind is not None:
        parts.append(f"wind {round(wind)} kilometres per hour")
    return ", ".join(parts) + ", sir."


def get_weather(location: str | None = None) -> str:
    """Resolve a location, fetch, and format. Core entry (tests patch _geocode/_fetch)."""
    place = (location or os.getenv("WEATHER_LOCATION") or "").strip()
    if not place:
        return ("Where, sir? Tell me a city, or set WEATHER_LOCATION in the env "
                "file for a default.")
    try:
        geo = _geocode(place)
    except Exception as e:
        raise registry.ToolError(f"weather lookup failed: {e}") from e
    if not geo:
        return f"I couldn't find a place called {place!r}, sir."
    try:
        data = _fetch(geo["lat"], geo["lon"])
    except Exception as e:
        raise registry.ToolError(f"weather lookup failed: {e}") from e
    return _format(geo["label"], data)


# GATED — rule #6. Reachable only via an explicit trigger (allow_gated=True).
registry.register("weather", get_weather, gated=True,
                  description="GATED current weather + short forecast for a place "
                              "(keyless Open-Meteo; explicit trigger only).")
