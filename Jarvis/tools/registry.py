"""
Tool registry — the single chokepoint for every capability Jarvis can invoke.

A Tool is a named callable plus a `gated` flag. Gated tools (CLAUDE.md rule #6 —
web search) are NEVER runnable unless the caller explicitly opts in with
allow_gated=True, which only the explicit-trigger path in the voice loop sets.
This keeps risky capabilities out of the default toolset by construction, not by
convention.

Tools are registered by their owning module (e.g. tools/browser.py calls
register(...)) so adding a capability never means editing this file. Phase 3A
registers a couple of safe built-ins so the routine engine has something to run.
"""

import contextvars
from dataclasses import dataclass
from typing import Callable


@dataclass
class Tool:
    name: str
    fn: Callable
    gated: bool = False          # rule #6: gated tools need explicit opt-in
    description: str = ""


_REGISTRY: dict[str, Tool] = {}

# Per-turn tool-call trace (data collection — see dispatch/trace.py). A turn calls
# start_trace() at its top; every run() in that turn (incl. those inside the
# brain lane) records (name, args, real_result, ok); the loop reads it via
# stop_trace() and writes one JSONL record. A contextvar so background threads
# (default None) never pollute the turn's buffer. No-op unless a turn is recording.
_trace: contextvars.ContextVar = contextvars.ContextVar("registry_trace", default=None)


def start_trace() -> list:
    """Begin recording this turn's tool calls; returns the (empty) buffer."""
    buf: list = []
    _trace.set(buf)
    return buf


def stop_trace() -> list:
    """Return this turn's recorded tool calls and stop recording."""
    buf = _trace.get()
    _trace.set(None)
    return buf or []


def _trace_args(args, kwargs) -> dict:
    """JSON-safe, length-capped snapshot of a call's arguments."""
    try:
        out: dict = {}
        if args:
            out["args"] = [str(a)[:200] for a in args]
        if kwargs:
            out["kwargs"] = {k: str(v)[:200] for k, v in kwargs.items()}
        return out
    except Exception:
        return {}


class ToolError(Exception):
    """Raised when a tool can't be run (missing, gated without opt-in, etc.)."""


def register(name: str, fn: Callable, *, gated: bool = False,
             description: str = "") -> None:
    """Register (or replace) a tool under `name`."""
    _REGISTRY[name.lower()] = Tool(name.lower(), fn, gated, description)


def get(name: str) -> Tool | None:
    return _REGISTRY.get(name.lower())


def names() -> list[str]:
    return sorted(_REGISTRY)


def run(name: str, *args, allow_gated: bool = False, **kwargs):
    """
    Run a registered tool by name.

    Raises ToolError if the tool is unknown, or if it is gated and the caller
    did not explicitly opt in (allow_gated=True). The gate is the enforcement
    point for rule #6 — a routine or the default path can never trip a gated
    tool by accident.
    """
    tool = get(name)
    if tool is None:
        raise ToolError(f"unknown tool: {name!r}")
    if tool.gated and not allow_gated:
        raise ToolError(f"tool {name!r} is gated and requires an explicit trigger")
    buf = _trace.get()
    try:
        result = tool.fn(*args, **kwargs)
    except Exception as e:
        if buf is not None:
            buf.append({"name": name, "args": _trace_args(args, kwargs),
                        "real_result": f"{type(e).__name__}: {e}", "ok": False})
        raise
    if buf is not None:
        buf.append({"name": name, "args": _trace_args(args, kwargs),
                    "real_result": str(result)[:600], "ok": True})
    return result


# --- Phase 3A safe built-ins -------------------------------------------------
# Minimal, side-effect-light actions so routines do something real and testable
# before the external integrations (browser/OBS/launch) arrive in 3B/3C.

def _register_builtins() -> None:
    def say(text: str) -> str:
        """Return a fixed line of text for the caller to speak (see engine)."""
        return text

    register("say", say, description="Produce a fixed line of text to speak.")


_register_builtins()
