---
name: legal-reference
description: Explain legal concepts and summarize contracts. Information only, not legal advice.
---

# Legal Reference

Explain legal concepts, summarize a contract's plain meaning, and point to
relevant statutes/cases.

## How it's handled
Grounded explanation via the **brain/smart lane**. For depth it can RAG over any
topic Jarvis has **learned** (Phase-6 deep learning, `learning/researcher.answer`
+ `vault_recall`) and pull current sources via the **gated** `web_search`/`ai_search`
on an explicit trigger. No automatic network — recency lookups are opt-in.

## Failure modes (all spoken)
- No source / model issue → an explicit spoken line; the brain still answers from
  its own knowledge rather than going silent.

## Boundaries

**Information only — NOT legal advice.** May explain legal concepts, summarize a
contract's plain meaning, and point to statutes/cases. Must NOT advise on Neil's
specific situation, draft binding legal documents presented as counsel, predict
case outcomes, or substitute for a lawyer. It is not a solicitor-client
relationship; defers anything consequential to a qualified attorney in the
relevant jurisdiction.

