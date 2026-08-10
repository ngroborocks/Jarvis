"""
Working-memory budget — keep the in-RAM conversation list bounded.

Tier-one working memory (brain/llm.py `messages`) grows by one user+assistant
pair every turn. Left unbounded it eventually overflows the local model's context
and slows every reply. This module enforces a configurable cap: when the
conversation exceeds it, the OLDEST turns are summarized by the local model
(qwen3 / Ollama) into the vault's `raw/` tier and then dropped from `messages`,
so recent context stays sharp while older context is preserved as durable notes.

Design constraints (from the build brief):
  - **Cap lives in config, tunable** — see `MAX_TURNS` / JARVIS_WORKING_MEM_MAX_TURNS.
  - **Summarize via the local model**, with a **plain-truncation fallback** if the
    model is unavailable, so a summary failure never blocks the trim. (Truncation
    is safe: every exchange is already in the append-only journal for recovery.)
  - The trim path touches ONLY `messages` and `vault/raw/` (via vault.capture).
    It must NEVER touch journal.md or the rest of the vault.

ADDITIVE / non-invasive: this module reads `llm.messages` and reuses `llm._mem_lock`
but does not modify any existing logic in brain/llm.py. It is invoked from the
non-protected turn loop (voice/loop.py) after each exchange is recorded.
"""

from __future__ import annotations

import contextlib
import os
from datetime import datetime
from typing import Callable

from memory import vault

# --- config (tunable) --------------------------------------------------------
# A "turn" = one user+assistant pair (2 messages). The system/persona message at
# index 0 is always preserved. Override with JARVIS_WORKING_MEM_MAX_TURNS in .env.
_DEFAULT_MAX_TURNS = 20


def cap() -> int:
    """Current working-memory cap in turns (env-overridable, tunable at runtime)."""
    try:
        return max(1, int(os.getenv("JARVIS_WORKING_MEM_MAX_TURNS",
                                    str(_DEFAULT_MAX_TURNS))))
    except ValueError:
        return _DEFAULT_MAX_TURNS


MAX_TURNS = _DEFAULT_MAX_TURNS          # introspectable default; cap() is authoritative


def _render(turns: list[dict]) -> str:
    """Render conversation messages as plain 'Speaker: text' lines for summarizing."""
    label = {"user": "User", "assistant": "Jarvis", "system": "Note"}
    lines = []
    for m in turns:
        who = label.get(m.get("role", ""), m.get("role", "?"))
        lines.append(f"{who}: {m.get('content', '')}")
    return "\n".join(lines)


def _summarize_via_ollama(turns: list[dict]) -> str | None:
    """Summarize old turns with the local model. Returns None on ANY failure
    (Ollama down, model missing, timeout) so the caller falls back to truncation."""
    try:
        import ollama
        from brain import llm                       # for the configured local MODEL
        prompt = (
            "Summarize the earlier conversation below between a user and the "
            "assistant Jarvis into a concise factual note. Capture key facts, "
            "decisions, names, and open threads; drop pleasantries. Plain prose, "
            "no preamble.\n\n" + _render(turns)
        )
        resp = ollama.chat(model=llm.MODEL,
                           messages=[{"role": "user", "content": prompt}])
        text = (resp.get("message", {}).get("content") or "").strip()
        return text or None
    except Exception:
        return None


def maybe_trim(
    messages: list[dict] | None = None,
    *,
    max_turns: int | None = None,
    summarizer: Callable[[list[dict]], str | None] | None = None,
    capture_fn: Callable[..., object] | None = None,
    lock=None,
) -> bool:
    """Trim working memory if it exceeds the cap. Returns True if it trimmed.

    Steps when over budget:
      1. Snapshot the oldest turns beyond the cap (under `lock`).
      2. Summarize them with `summarizer` (default: local Ollama). On failure,
         fall back to plain truncation — the journal already holds every exchange.
      3. If summarized, persist the summary to vault/raw/ via `capture_fn` and
         re-insert a single compact summary message so context isn't lost.
      4. Drop the old turns from `messages` (in place).

    All collaborators are injectable so tests can exercise both the summarize and
    the truncate paths with zero network and a throwaway vault.
    """
    if messages is None:
        from brain import llm
        messages = llm.messages
        if lock is None:
            lock = llm._mem_lock
    keep = (max_turns if max_turns is not None else cap()) * 2   # messages, not turns
    summarizer = summarizer or _summarize_via_ollama
    capture_fn = capture_fn or vault.capture
    guard = lock if lock is not None else contextlib.nullcontext()

    # 1) snapshot under lock — decide what to drop without holding it during the
    #    (potentially slow) model call.
    with guard:
        conversation = messages[1:]                 # index 0 = persona, always kept
        if len(conversation) <= keep:
            return False
        drop = len(conversation) - keep
        old = list(conversation[:drop])

    # 2) summarize outside the lock (slow); None -> truncation fallback.
    summary = None
    try:
        summary = summarizer(old)
    except Exception:
        summary = None

    # 3) persist the summary to the vault (raw tier). Never touches journal.md.
    if summary:
        try:
            capture_fn(summary,
                       title="working-memory summary "
                             + datetime.now().strftime("%Y%m%d-%H%M%S"))
        except Exception:
            pass                                    # a vault hiccup must not block the trim

    # 4) mutate messages under lock, re-verifying nothing shifted underneath us
    #    (e.g. a concurrent FORGET-ALL wiped the list).
    with guard:
        if len(messages) - 1 <= keep or messages[1:1 + drop] != old:
            return False                            # state changed; retry next turn
        del messages[1:1 + drop]
        if summary:
            messages.insert(1, {
                "role": "system",
                "content": "[Earlier conversation summary]\n" + summary,
            })
    return True
