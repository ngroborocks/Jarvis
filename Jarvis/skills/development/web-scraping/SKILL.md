---
name: web-scraping
description: Fetch and extract data from web pages.
tools: browser_tab, web_search
---

# Web Scraping

Pull information off the web by REUSING existing tools — no new scraper:

- **`web_search`** (gated) for instant facts/links via the DuckDuckGo fetcher.
- **`browser_tab`** to open a page in the real (Playwright-driven) Chrome for
  pages that need a rendered browser.
- For multi-page extraction, hand the job to the **smart lane** (`code_dispatch`)
  which can drive Playwright with full logic.

## Gating (rule #6)

`web_search` is `gated=True` and runs only on an explicit search trigger
(`allow_gated=True`); it is not in `_SAFE_TOOLS`. `browser_tab` opens a tab only.

## Failure modes (all spoken)

- No result from search → an explicit "I couldn't pull anything…" line.
- Network error → a spoken ToolError, never a traceback.

## TODO
- A structured `extract(url, selector)` tool once a concrete recurring need exists.
