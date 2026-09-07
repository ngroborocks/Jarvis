"""Teacher-batch harness infrastructure: OpenRouter client, tool-schema loader,
sandbox dispatcher (safety policy + honesty chokepoint), ntfy, budget tracking.

CRITICAL ORDER: prepare_env() redirects JARVIS_VAULT_DIR into the sandbox and puts
Jarvis/ on sys.path. It MUST run before load_registry() (which imports the tool
modules and memory.vault). run_batch.py calls prepare_env() at the very top.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

import config

# The 47 model-callable tools -> single positional arg name (None = no arg).
# Snapshot of brain/agent.py _SAFE_TOOLS + _ARG_NAME (kept here so teacher/ is
# self-contained and never imports the protected brain package).
TOOL_ARG: dict[str, str | None] = {
    "app_open": "name", "browser_tab": "url", "window_list": None,
    "window_minimize": "title", "window_restore": "title", "window_maximize": "title",
    "window_focus": "title", "window_close": "title",
    "file_search": "query", "file_open": "path", "file_read": "path",
    "folder_list": "path", "screen_capture": None, "screen_describe": None,
    "screen_click": "target",
    "note_add": "text", "note_read": None, "task_add": "text", "task_list": None,
    "task_done": "spec", "journal_add": "text", "journal_read": None,
    "reminder_add": "text", "reminder_list": None, "flashcard_add": "spec",
    "flashcard_quiz": None, "contact_add": "spec", "contact_lookup": "query",
    "daily_brief": None, "vault_search": "query", "vault_read": "name",
    "vault_recall": "query", "regex_test": "spec", "calculate": "expr",
    "dispatch_status": None, "skill_list": "query", "usage_report": None,
    "self_check": None, "vault_review": None, "system_stats": None,
    "gpu_status": None, "process_list": None, "network_info": None,
    "clipboard_read": None, "obs_start_stream": None, "obs_stop_stream": None,
    "obs_scene": "name",
}


# --- .env reading (self-contained; no dependency on load_dotenv CWD) ----------
def _dotenv(key: str) -> str:
    env = config.JARVIS_DIR / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return os.environ.get(key, "")


def openrouter_key() -> str:
    return _dotenv("OPENROUTER_API_KEY")


# --- ntfy (reuses the project's NTFY config; fail-soft) -----------------------
def notify(title: str, message: str, tags: str | None = None) -> None:
    topic = _dotenv("NTFY_TOPIC")
    if not topic:
        print(f"[ntfy disabled] {title}: {message}")
        return
    server = (_dotenv("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    headers = {"Title": title}
    if tags:
        headers["Tags"] = tags
    try:
        req = urllib.request.Request(f"{server}/{topic}",
                                     data=message.encode("utf-8"),
                                     headers=headers, method="POST")
        urllib.request.urlopen(req, timeout=10)
        print(f"[ntfy] {title}: {message}")
    except Exception as e:  # noqa: BLE001
        print(f"[ntfy failed, ignored] {e}")


# --- environment prep (BEFORE any Jarvis import) ------------------------------
def prepare_env() -> None:
    config.SANDBOX_VAULT_DIR.mkdir(parents=True, exist_ok=True)
    os.environ["JARVIS_VAULT_DIR"] = str(config.SANDBOX_VAULT_DIR)
    os.environ["JARVIS_SKILLS_DIR"] = str(config.JARVIS_DIR / "skills")
    import sys
    p = str(config.JARVIS_DIR)
    if p not in sys.path:
        sys.path.insert(0, p)


_REGISTRY = None
_HONESTY = None


def load_registry():
    """Populate + return (registry, honesty) from the live Jarvis code (read-only)."""
    global _REGISTRY, _HONESTY
    if _REGISTRY is None:
        from tools import bootstrap, registry
        bootstrap.register_all()
        from dispatch import honesty
        _REGISTRY, _HONESTY = registry, honesty
    return _REGISTRY, _HONESTY


def build_tool_schema(registry) -> list[dict]:
    """OpenAI-style function schema for the 47 callable tools (same set the runtime
    brain exposes), descriptions pulled live from the registry."""
    tools = []
    for name, arg in TOOL_ARG.items():
        t = registry.get(name)
        desc = (t.description if t else "") or name
        params = {"type": "object", "properties": {}, "required": []}
        if arg:
            params["properties"][arg] = {"type": "string",
                                         "description": f"{arg} for {name}"}
            params["required"] = [arg]
        tools.append({"type": "function",
                      "function": {"name": name, "description": desc,
                                   "parameters": params}})
    return tools


# --- sandbox ------------------------------------------------------------------
def reset_sandbox() -> None:
    """Recreate a clean sandbox (and its redirected vault) between tasks."""
    if config.SANDBOX_DIR.exists():
        shutil.rmtree(config.SANDBOX_DIR, ignore_errors=True)
    config.SANDBOX_VAULT_DIR.mkdir(parents=True, exist_ok=True)


def _sandbox_path(arg: str) -> Path | None:
    """Resolve a file arg inside the sandbox; None if it escapes."""
    a = (arg or "").strip().strip('"').strip("'")
    if a in ("", ".", "here", "current folder", "this folder", "the current folder"):
        return config.SANDBOX_DIR
    p = Path(a)
    if not p.is_absolute():
        p = config.SANDBOX_DIR / p
    try:
        p = p.resolve()
        p.relative_to(config.SANDBOX_DIR.resolve())
        return p
    except Exception:
        return None


class Dispatcher:
    """Executes a teacher's tool call under the sandbox safety policy."""

    def __init__(self, registry, honesty):
        self.registry = registry
        self.honesty = honesty

    def _arg_value(self, name: str, args: dict):
        pname = TOOL_ARG.get(name)
        if pname is None:
            return None
        if isinstance(args, dict):
            if pname in args:
                return args[pname]
            # fall back to the first string value the model provided
            for v in args.values():
                if isinstance(v, (str, int, float)):
                    return v
        return None

    def execute(self, name: str, args: dict) -> dict:
        """Return {result, ok, simulated}."""
        name = (name or "").strip()
        val = self._arg_value(name, args)

        if name in config.REAL_SAFE:
            try:
                out = (self.honesty.run_tool_honestly(name, val) if val is not None
                       else self.honesty.run_tool_honestly(name))
            except Exception as e:  # noqa: BLE001
                # A malformed call (e.g. calculate() with no expr) used to crash the
                # whole eval run (hermes3:8b, 2026-09-07). It is the MODEL's failure:
                # surface it as a failed tool result and keep grading.
                return {"result": f"error: {type(e).__name__}: {e}", "ok": False,
                        "simulated": False}
            return {"result": out.message, "ok": out.ok, "simulated": False}

        if name in config.PATHGUARDED:
            sp = _sandbox_path(str(val) if val is not None else "")
            if sp is None:
                return {"result": "refused: path is outside the sandbox",
                        "ok": False, "simulated": False}
            try:
                out = self.honesty.run_tool_honestly(name, str(sp))
            except Exception as e:  # noqa: BLE001
                return {"result": f"error: {type(e).__name__}: {e}", "ok": False,
                        "simulated": False}
            return {"result": out.message, "ok": out.ok, "simulated": False}

        # everything else -> simulate (never execute a real-world side effect)
        tmpl = config.SIM_RESULTS.get(name, f"[SANDBOX-SIM] {name} not executed.")
        try:
            msg = tmpl.format(arg=val)
        except Exception:
            msg = tmpl
        return {"result": msg, "ok": True, "simulated": True}


def apply_setup(setup: dict, dispatcher: Dispatcher) -> None:
    """Create dummy files and pre-populate vault state (NOT part of the trace)."""
    if not setup:
        return
    for f in setup.get("files", []):
        (config.SANDBOX_DIR / f["name"]).write_text(f.get("content", ""),
                                                    encoding="utf-8")
    for s in setup.get("seed_tools", []):
        dispatcher.execute(s["tool"], {TOOL_ARG.get(s["tool"], "arg"): s.get("arg")})


# --- OpenRouter client --------------------------------------------------------
class TeacherAPIError(Exception):
    pass


class TeacherCreditError(TeacherAPIError):
    """Non-retryable auth/credit failure (HTTP 401/402/403) — halt the leg."""


class OpenRouterClient:
    def __init__(self, api_key: str):
        self.api_key = api_key

    def chat(self, model: str, messages: list, tools: list) -> tuple[dict, dict]:
        """One chat completion. Retries per config; raises TeacherAPIError on
        exhaustion. Returns (assistant_message, usage)."""
        body = json.dumps({
            "model": model, "messages": messages, "tools": tools,
            "tool_choice": "auto", "temperature": 0.3, "max_tokens": 1024,
            "usage": {"include": True},   # OpenRouter returns usage.cost per call
        }).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/ngroborocks/Jarvis",
            "X-Title": "Jarvis teacher-batch",
        }
        consecutive = 0
        attempts = 0
        while True:
            attempts += 1
            try:
                req = urllib.request.Request(
                    f"{config.OPENROUTER_BASE_URL}/chat/completions",
                    data=body, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=180) as r:
                    data = json.loads(r.read().decode("utf-8"))
                if "error" in data:
                    raise TeacherAPIError(str(data["error"]))
                return data["choices"][0]["message"], (data.get("usage") or {})
            except urllib.error.HTTPError as e:
                if e.code in (401, 402, 403):        # auth/credit -> non-retryable
                    raise TeacherCreditError(f"HTTP {e.code} {e.reason} "
                                             "(OpenRouter credit/auth)")
                err = f"HTTP {e.code} {e.reason}"
            except Exception as e:  # noqa: BLE001
                err = str(e)
            consecutive += 1
            print(f"[api] failure {consecutive} (attempt {attempts}): {err}")
            if consecutive >= config.API_RETRY_CONSECUTIVE:
                if attempts > 2 * config.API_RETRY_CONSECUTIVE:  # waited + retried
                    raise TeacherAPIError(f"API exhausted: {err}")
                print(f"[api] waiting {config.API_RETRY_WAIT_S}s before retry")
                time.sleep(config.API_RETRY_WAIT_S)
                consecutive = 0
