"""
Council flag + config. OFF by default (JARVIS_COUNCIL). Local-model-first: the
default model id comes from JARVIS_COUNCIL_MODEL, falling back to the app's
OLLAMA_MODEL — NEVER a hardcoded frontier model.
"""

from __future__ import annotations

import os
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent
TRACES_DIR = PKG_DIR / "traces"

# Cap on subgoals a plan may contain (mirrors the planner prototype's guard).
MAX_SUBGOALS = 8


def enabled() -> bool:
    """True only when JARVIS_COUNCIL is explicitly on. Default OFF."""
    return os.getenv("JARVIS_COUNCIL", "0").strip().lower() in (
        "1", "on", "true", "yes")


def council_model() -> str:
    """Local-model-first model id for the council's default model call. Config
    driven: JARVIS_COUNCIL_MODEL, else the app's OLLAMA_MODEL, else a local 8B.
    No frontier model is hardcoded — escalation is the caller's choice via an
    injected model_fn."""
    return (os.getenv("JARVIS_COUNCIL_MODEL")
            or os.getenv("OLLAMA_MODEL", "llama3.1:8b"))
