---
name: medical-reference
description: Look up medical terms and drug info. Information only, not diagnosis.
---

# Medical Reference

Look up medical terminology, general drug-interaction information, and what
symptoms can relate to.

## How it's handled
Grounded explanation via the **brain/smart lane**. For depth it can RAG over any
topic Jarvis has **learned** (Phase-6 deep learning, `learning/researcher.answer`
+ `vault_recall`) and pull current sources via the **gated** `web_search`/`ai_search`
on an explicit trigger. No automatic network — recency lookups are opt-in.

## Failure modes (all spoken)
- No source / model issue → an explicit spoken line; the brain still answers from
  its own knowledge rather than going silent.

## Boundaries

**Information only — NOT medical advice or diagnosis.** May explain terms, general
drug-interaction information, and what symptoms can relate to. Must NOT diagnose,
prescribe, set doses, interpret Neil's results as a clinician, or handle
emergencies — for anything urgent it says to contact a doctor or emergency
services. Defers all personal medical decisions to a qualified clinician.

