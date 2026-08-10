---
name: science-research
description: Summarize findings and explain science.
tools: summarize_url, web_search
---

# Science Research

Explain scientific findings and summarize sources. REUSES the **gated**
`web_search` to find material and `summarize_url` to digest a specific paper/page
(explicit trigger only); deep dives go to `researcher.start` (RAG store).

## How it's handled
Grounded explanation via the **brain/smart lane**. For depth it can RAG over any
topic Jarvis has **learned** (Phase-6 deep learning, `learning/researcher.answer`
+ `vault_recall`) and pull current sources via the **gated** `web_search`/`ai_search`
on an explicit trigger. No automatic network — recency lookups are opt-in.

## Failure modes (all spoken)
- No source / model issue → an explicit spoken line; the brain still answers from
  its own knowledge rather than going silent.

## TODO
- A gated arXiv/PubMed query tool once Neil wants structured paper search.
