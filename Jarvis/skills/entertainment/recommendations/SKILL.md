---
name: recommendations
description: Suggest games, music, films to try.
tools: web_search
---

# Recommendations

Suggest what to play/listen/watch next. The taste/reasoning is the **smart lane**
(local model in persona); for current/what's-new options it can pull from the
**gated** `web_search` on an explicit trigger.

## Gating (rule #6)
`web_search` is `gated=True` and NOT in `_SAFE_TOOLS` — recency lookups run only
on an explicit search trigger.

## Failure modes (all spoken)
- No search result → an explicit spoken line; the brain still offers a
  model-based suggestion rather than going silent.

## TODO
- Personalise from Steam playtime / Spotify history once those add-ons land.
