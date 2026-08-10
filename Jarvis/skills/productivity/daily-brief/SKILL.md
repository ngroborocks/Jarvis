---
name: daily-brief
description: Morning rollup of calendar, news, tasks, and weather.
tools: daily_brief
---

# Daily Brief

One spoken morning rollup composed from the other skills. It does NOT reimplement
anything — it reuses the existing Phase-7 briefing engine (`copilot/briefing.py`),
which assembles every connected source in `copilot/sources.py`.

## Composes

- **tasks** — open to-dos from `vault/tasks.md` (the `tasks` skill), always on.
- **weather** — today's conditions (the `weather` skill), opt-in via `WEATHER_LOCATION`.
- **news** — headlines by topic (the `news` skill), opt-in via `NEWS_TOPICS`.
- **calendar / email** — when Google Workspace is connected.
- **system / storage / learning / dispatch / jobs** — always-on local sources.

Missing or opt-out sources are skipped silently; it ends with a short prioritized
recommendation list (alerts first), optionally tightened by the local model.

## How it works

- `daily_brief()` → `copilot.briefing.briefing()`. Implemented in
  `tools/daily_brief.py`.
- Also voice-triggered ("morning briefing", "how's everything", "status report")
  and schedulable via `JARVIS_BRIEFING_TIME`.

## Gating

The rollup is read-only. Its only network sub-fetches (weather/news) happen for
sources the user explicitly opted into (`WEATHER_LOCATION` / `NEWS_TOPICS`), so a
scheduled briefing performs no surprise external calls.

## TODO

- Add reminders to the rollup once the `reminders` skill lands.
