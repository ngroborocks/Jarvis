"""Self-contained ntfy push for the training daemon.

Reuses the project's existing ntfy config (NTFY_TOPIC / NTFY_SERVER). To keep
training/ self-contained it does NOT import Jarvis/agents; it reads those keys from
the environment and, if absent, parses Jarvis/.env for them. Fail-soft: a push
failure is logged, never raised, so it can't break a training run.
"""
from __future__ import annotations

import os
import urllib.request
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent  # repo root


def _from_dotenv(key: str) -> str | None:
    env = _ROOT / "Jarvis" / ".env"
    if not env.is_file():
        return None
    try:
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        return None
    return None


def _cfg(key: str, default: str = "") -> str:
    return os.environ.get(key) or _from_dotenv(key) or default


def topic() -> str:
    return _cfg("NTFY_TOPIC", "")


def send(title: str, message: str, priority: str = "default",
         tags: str | None = None) -> bool:
    """Best-effort ntfy push. Returns True if a request was sent."""
    t = topic()
    if not t:
        print(f"[notify] (disabled, no NTFY_TOPIC) {title}: {message}")
        return False
    server = _cfg("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    headers = {"Title": title, "Priority": priority}
    if tags:
        headers["Tags"] = tags
    try:
        req = urllib.request.Request(
            f"{server}/{t}", data=message.encode("utf-8"),
            headers=headers, method="POST")
        urllib.request.urlopen(req, timeout=10)
        print(f"[notify] sent: {title}: {message}")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[notify] push failed (ignored): {e}")
        return False
