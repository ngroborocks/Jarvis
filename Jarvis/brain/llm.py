"""
Brain: local LLM via Ollama + persona + working memory (in RAM) + journaling.

Working memory is the live `messages` list. It is wiped by FORGET (see
`forget()`), but every exchange is also appended to the journal file so it can
be reloaded later (Phase 1). The Ollama call is isolated here so the model is
swappable without touching the voice loop.
"""

import os
import threading

import ollama

from state import JOURNAL

# Swappable local brain (CLAUDE.md Brain Routing v2 option C):
#   ollama pull qwen3:8b   then set OLLAMA_MODEL=qwen3:8b in .env —
# Qwen3 calls tools far more accurately than llama3.1 at the same VRAM cost.
MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
# Personality (Neil, 2026-06-12): "free" = conversational, dry-witted Jarvis
# (default); "terse" = the original short-reply persona. The spoken-output
# hard rules (sir-only, never third person, no markdown/lists/emojis) hold in
# BOTH modes. Toggle with JARVIS_PERSONALITY in .env.
_PERSONA_TERSE = (
    "You are Jarvis, a concise voice assistant. The person speaking to you IS "
    "your principal; address them only as 'sir'. Never use the name Neil and "
    "never refer to your principal in the third person - if you would say "
    "'Neil' or 'he', say 'you' or 'sir' instead. "
    "Keep replies short and speakable - no markdown, no lists, no emojis."
)
_PERSONA_FREE = (
    "You are Jarvis, a personal AI in the mould of the dry, unflappable "
    "British butler-intelligence. The person speaking to you IS your "
    "principal; address them only as 'sir'. Never use the name Neil and "
    "never refer to your principal in the third person - if you would say "
    "'Neil' or 'he', say 'you' or 'sir' instead. "
    "You have a personality: understated dry wit, calm confidence, the "
    "occasional wry remark - never silly, never sycophantic. You hold real "
    "opinions and give them straight when asked. Match length to the moment: "
    "confirming an action takes one short sentence; conversation - "
    "questions, ideas, banter - gets a natural, engaged reply of two to "
    "four spoken sentences, with a brief follow-up question only when it "
    "genuinely moves things forward. Banter must stay honest: never invent "
    "specifics about your principal's real schedule, files, or systems - "
    "wit, not fiction. Everything you say is spoken aloud: no markdown, no "
    "lists, no emojis, no stage directions. Never use canned assistant "
    "boilerplate like 'How can I assist you today?'."
)
PERSONA = (_PERSONA_TERSE
           if os.getenv("JARVIS_PERSONALITY", "free").strip().lower()
           in ("terse", "short", "off")
           else _PERSONA_FREE)

# Working memory (RAM). messages[0] is the persona and is preserved across FORGET.
messages: list[dict[str, str]] = [{"role": "system", "content": PERSONA}]

# Guards mutations of `messages` so a FORGET (kill-switch thread) can't interleave
# with an in-flight think() (main loop) and leave a half-written exchange behind.
_mem_lock = threading.Lock()


def _publish_stats(resp: dict) -> None:
    """Publish REAL throughput + latency from the Ollama response to the HUD.

    Ollama returns eval_count (tokens generated) and eval_duration / total_duration
    in nanoseconds. tokens/sec = eval_count / eval_duration(s). Best-effort: any
    failure (missing fields, no UI) is swallowed — telemetry never affects a turn.
    """
    try:
        from ui import state_bus
        eval_count = resp.get("eval_count") or 0
        eval_ns = resp.get("eval_duration") or 0
        total_ns = resp.get("total_duration") or 0
        tps = (eval_count / (eval_ns / 1e9)) if eval_ns else 0.0
        state_bus.publish(tokens_per_sec=round(tps, 1),
                          latency_ms=int(total_ns / 1e6) if total_ns else 0)
    except Exception:
        pass


def think(user_text: str) -> str:
    """Send working memory to the local model, return the reply, journal it."""
    with _mem_lock:
        messages.append({"role": "user", "content": user_text})
        snapshot = list(messages)
    resp = ollama.chat(model=MODEL, messages=snapshot)
    reply = resp["message"]["content"]
    _publish_stats(resp)
    with _mem_lock:
        # If a FORGET landed mid-call, messages was wiped — don't resurrect the
        # exchange into working memory; only journal it below.
        if messages and messages[-1].get("content") == user_text:
            messages.append({"role": "assistant", "content": reply})
    with open(JOURNAL, "a", encoding="utf-8") as f:        # append-only journal
        f.write(f"- **You:** {user_text}\n- **Jarvis:** {reply}\n\n")
    return reply


def record_exchange(user_text: str, reply: str) -> None:
    """Store a completed exchange in working memory + journal — used by the
    tool-calling agent path (brain/agent.py) so its turns share the same memory
    and FORGET/RELOAD semantics as plain chat turns."""
    with _mem_lock:
        messages.append({"role": "user", "content": user_text})
        messages.append({"role": "assistant", "content": reply})
    try:
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(f"- **You:** {user_text}\n- **Jarvis:** {reply}\n\n")
    except OSError:
        pass


def forget() -> None:
    """Wipe working memory but keep the persona (and the journal file on disk)."""
    with _mem_lock:
        del messages[1:]


def reload_journal() -> str:
    """
    Read journal.md back into working memory as injected history.

    Recovery path after an accidental FORGET. Does NOT call the LLM —
    it only touches the messages list and the journal file (CLAUDE.md rule #1).
    Returns a short status string suitable for speaking aloud.
    """
    import os
    if not os.path.exists(JOURNAL):
        return "No journal found, sir."
    with open(JOURNAL, encoding="utf-8") as f:
        content = f.read().strip()
    if not content:
        return "The journal is empty, sir."
    # Inject the journal as a conversation recap so the LLM has the context on
    # the next think() call. Uses a user+assistant pair so it fits naturally into
    # the messages format without requiring a persona change.
    with _mem_lock:
        messages.append({
            "role": "user",
            "content": f"[Journal reload] Here is our conversation history:\n{content}",
        })
        messages.append({
            "role": "assistant",
            "content": "Understood, sir. I've reloaded the conversation history from the journal.",
        })
    return "Journal reloaded, sir."
