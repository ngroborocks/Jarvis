---
name: summarize-url
description: Fetch a web page and summarize it (gated).
tools: summarize_url
---

# Summarize URL

Give Jarvis a link and get a short spoken summary. Backed by
`tools/summarize_url.py`, which REUSES the research fetcher
(`researcher._fetch_url` / `_strip_html`) and the local model — no new HTTP, no
new model, no Claude spend.

## Gating (rule #6)
Makes a network request, so `summarize_url` is `gated=True`, NOT in `_SAFE_TOOLS`,
and runs only via the explicit "summarize this link" trigger.

## Failure modes (all spoken, never silent)
- No URL → asks which link. Bad/again-unfetchable URL → spoken ToolError.
- Empty/too-thin page → "There was nothing readable on that page, sir."
- Model down → "I fetched it, sir, but couldn't reach the model to summarize."
- Empty summary → an explicit "came back empty" line.

## TODO
- Cache the fetched text as a `vault/raw/` note so follow-up questions are free.
