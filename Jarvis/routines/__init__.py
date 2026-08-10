"""
Routines package (Phase 3).

Named, deterministic rules of the form `trigger phrase -> [actions]`. Routines are
intercepted in the voice loop BEFORE the LLM, so a "start my stream" runs an exact
sequence rather than something the model improvised. They persist to routines.json
and SURVIVE a FORGET (CLAUDE.md: routines/skills are not wiped by FORGET — only
conversation memory is).
"""
