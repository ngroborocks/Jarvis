---
name: history
description: Explain historical events and context.
---

# History

Explain historical events, figures, causes, and consequences, and connect them to
Neil's questions.

## How it's handled
Grounded explanation via the **brain/smart lane**. For depth it can RAG over any
topic Jarvis has **learned** (Phase-6 deep learning, `learning/researcher.answer`
+ `vault_recall`) and pull current sources via the **gated** `web_search`/`ai_search`
on an explicit trigger. No automatic network — recency lookups are opt-in.

## Failure modes (all spoken)
- No source / model issue → an explicit spoken line; the brain still answers from
  its own knowledge rather than going silent.

## TODO
- Offer "learn this period properly" -> `researcher.start` for a deep dive.
