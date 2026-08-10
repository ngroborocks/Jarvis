"""
Default council model call — LOCAL-MODEL-FIRST, injectable.

Every council agent takes a `model_fn(prompt) -> str | None`. The default here
calls the local Ollama model the rest of Jarvis already uses (config.council_model
-> JARVIS_COUNCIL_MODEL / OLLAMA_MODEL), so the harness is local/free/private by
default and NEVER hardcodes a frontier model. Tests inject their own model_fn, so
nothing here runs offline.
"""

from __future__ import annotations

from typing import Callable

from . import config

# prompt -> raw text (or None on failure). None makes callers degrade honestly.
ModelFn = Callable[[str], "str | None"]


def default_model_fn(prompt: str) -> "str | None":
    """Call the local Ollama model (config-driven id). Returns None on any
    failure so an agent can degrade rather than invent output. Injectable: tests
    and any cloud-escalation path supply their own ModelFn instead."""
    try:
        import ollama
    except Exception as e:                       # dep absent -> degrade honestly
        print(f"[council] local model unavailable: {type(e).__name__}: {e}")
        return None
    model = config.council_model()
    try:
        resp = ollama.chat(model=model,
                           messages=[{"role": "user", "content": prompt}])
        return (resp.get("message", {}).get("content") or "").strip() or None
    except Exception as e:
        print(f"[council] local model call failed: {type(e).__name__}: {e}")
        return None
