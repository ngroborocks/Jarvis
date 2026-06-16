---
name: finance-markets
description: Explain instruments and summarize markets. Information only, not financial advice.
---

# Finance & Markets

Explain financial instruments, summarize public market/earnings information, and
define terms.

## How it's handled
Grounded explanation via the **brain/smart lane**. For depth it can RAG over any
topic Jarvis has **learned** (Phase-6 deep learning, `learning/researcher.answer`
+ `vault_recall`) and pull current sources via the **gated** `web_search`/`ai_search`
on an explicit trigger. No automatic network — recency lookups are opt-in.

## Failure modes (all spoken)
- No source / model issue → an explicit spoken line; the brain still answers from
  its own knowledge rather than going silent.

## Boundaries

**Information only — NOT financial advice.** May explain instruments, summarize
public earnings/filings, and report figures. Must NOT recommend buying/selling/
holding, suggest allocations or position sizes, predict prices, or tailor
guidance to Neil's finances; it never places trades or moves money. Defers any
real investment decision to a licensed financial professional.

