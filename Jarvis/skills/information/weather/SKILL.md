---
name: weather
description: Current conditions and forecast briefs.
tools: weather
---

# Weather

Current conditions plus today's high/low and rain chance for a place. Backend is
**Open-Meteo — free and keyless** (stdlib `urllib`, no API key, no dependency):
geocode the place name, then fetch the current weather + daily summary.

## How it works

- `weather(location)` → spoken conditions. Location: the spoken place, else the
  `WEATHER_LOCATION` env default.
- Implemented in `tools/weather.py` (WMO weather-code descriptions included).

## Gating (rule #6)

`weather` is a **gated** tool (it hits the network). It runs ONLY via an explicit
trigger — the voice loop's weather fast-path sets `allow_gated=True`. It is not in
the local agent's free tool list. The daily-brief includes a weather line only
when `WEATHER_LOCATION` is set (opt-in), so the always-on briefing makes no
surprise network calls.

## Voice triggers

- "what's the weather", "what's the forecast"
- "weather in <place>", "weather for <place>"

## TODO

- Optional: IP-based default location when `WEATHER_LOCATION` is unset.
- Optional: multi-day forecast on request ("weather this week").
