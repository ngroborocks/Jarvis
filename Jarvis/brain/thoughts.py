"""
Thought log (Neil's ask): a separate folder of what Jarvis was thinking/doing.

memory/thoughts/YYYY-MM-DD.md gets one structured line per turn — timestamp,
which lane handled it (tool/agent/chat/task/...), what was heard, what was
said/done. Distinct from journal.md (verbatim conversation for memory reload):
this is the day's ACTIVITY record, and the local LLM can summarize it on
request ("summarize your day"). Gitignored with the rest of memory/.

Best-effort everywhere — a logging failure can never touch a turn.
"""

import os
import time

from state import _CODE_DIR

THOUGHTS_DIR = os.path.join(_CODE_DIR, "memory", "thoughts")


def _path() -> str:
    os.makedirs(THOUGHTS_DIR, exist_ok=True)
    return os.path.join(THOUGHTS_DIR, time.strftime("%Y-%m-%d") + ".md")


def log_turn(user_text: str, reply: str, lane: str) -> None:
    """Append one activity line for this turn. Never raises."""
    try:
        line = (f"- {time.strftime('%H:%M:%S')} [{lane}] "
                f"heard: {user_text.strip()[:120]!r} -> "
                f"{reply.strip()[:160]!r}\n")
        with open(_path(), "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def summarize_today() -> str:
    """Spoken summary of today's activity via the local LLM."""
    try:
        with open(_path(), encoding="utf-8") as f:
            content = f.read().strip()
    except OSError:
        return "I haven't logged any activity today, sir."
    if not content:
        return "Nothing logged yet today, sir."
    try:
        import ollama
        from brain.llm import MODEL
        resp = ollama.chat(model=MODEL, messages=[{
            "role": "user",
            "content": ("Summarize this activity log as Jarvis reporting to "
                        "'sir' — 3-4 spoken sentences, what was done and "
                        "anything notable, no markdown:\n\n" + content[-6000:])}])
        out = resp["message"]["content"].strip()
        return out if len(out) > 20 else f"Today's log has {content.count(chr(10)) + 1} entries, sir."
    except Exception:
        n = content.count("\n") + 1
        return f"I've handled {n} exchanges today, sir; the log is in memory slash thoughts."
