---
name: explainer
description: Explain a concept simply.
tools: vault_recall
---

# Explainer

Explain a concept at the depth Neil asks for ("explain X like I'm five",
"go deeper"). The reasoning is the **brain/smart lane**. If Jarvis has previously
**learned** the topic (Phase-6 deep learning), it grounds the answer in the local
vector store via the research lane (`learning/researcher.answer`) and the vault
(`vault_recall`) instead of guessing.

## Failure modes (all spoken)
- Unknown/again-empty → an explicit line; the brain falls back to `llm.think`
  (never goes mute).

## TODO
- Auto-offer "want me to learn this properly?" → kicks off `researcher.start`.
