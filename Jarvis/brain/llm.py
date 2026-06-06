"""
Brain: local LLM via Ollama + persona + working memory (in RAM) + journaling.

Working memory is the live `messages` list. It is wiped by FORGET (see
`forget()`), but every exchange is also appended to the journal file so it can
be reloaded later (Phase 1). The Ollama call is isolated here so the model is
swappable without touching the voice loop.
"""

import ollama

from state import JOURNAL

MODEL = "llama3.1:8b"
PERSONA = (
    "You are Jarvis, a concise local voice assistant for Neil. "
    "Address him as 'sir' in most replies, occasionally 'Neil' for emphasis. "
    "Keep replies short and speakable - no markdown, no lists, no emojis."
)

# Working memory (RAM). messages[0] is the persona and is preserved across FORGET.
messages: list[dict[str, str]] = [{"role": "system", "content": PERSONA}]


def think(user_text: str) -> str:
    """Send working memory to the local model, return the reply, journal it."""
    messages.append({"role": "user", "content": user_text})
    reply = ollama.chat(model=MODEL, messages=messages)["message"]["content"]
    messages.append({"role": "assistant", "content": reply})
    with open(JOURNAL, "a", encoding="utf-8") as f:        # append-only journal
        f.write(f"- **You:** {user_text}\n- **Jarvis:** {reply}\n\n")
    return reply


def forget() -> None:
    """Wipe working memory but keep the persona (and the journal file on disk)."""
    del messages[1:]
