"""Skill-cache configuration (env-driven, mirrors tools/config.py style).

The master switch JARVIS_SKILLCACHE is also read in brain/agent.py to gate the
two hook sites; this module is the single source for the rest of skillcache.
"""
from __future__ import annotations

import os

_TRUE = ("1", "on", "true", "yes")


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in _TRUE


def enabled() -> bool:
    """Master switch. Default OFF."""
    return _flag("JARVIS_SKILLCACHE", "0")


def adapt_model() -> str:
    """Ollama model for constrained argument adaptation (spec: qwen3:8b)."""
    return os.getenv("JARVIS_SKILLCACHE_ADAPT_MODEL", "qwen3:8b").strip()
