"""v5 provider client: exponential backoff on 429 (rate limits), plus a
zero-network MockClient for --mock-teacher smoke testing.

Concurrency note: "8-12 in-flight" per provider is achieved by the
ORCHESTRATOR (generate_v5.py) spawning that many worker PROCESSES via
run_v5_batch.py, not by asyncio within one process — the sandbox's REAL_SAFE
tools (note_add/task_add/journal_add/...) write through a single
config.SANDBOX_VAULT_DIR path per process; true concurrent in-process access
would need per-call sandbox isolation the existing harness doesn't provide.
Separate processes each get their own TEACHER_SANDBOX_DIR (same pattern
gen_v4_big.py already uses), which is both simpler and safe.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

import config
import harness


class V5OpenRouterClient(harness.OpenRouterClient):
    """Same interface as harness.OpenRouterClient, with 429s handled by
    exponential backoff (2s, 4s, 8s, 16s, 32s, capped 60s) instead of the
    flat 60s-after-3-consecutive-failures the base client uses for all
    errors alike."""

    MAX_429_RETRIES = 8

    def chat(self, model: str, messages: list, tools: list) -> tuple[dict, dict]:
        body = json.dumps({
            "model": model, "messages": messages, "tools": tools,
            "tool_choice": "auto", "temperature": 0.3, "max_tokens": 1024,
            "usage": {"include": True},
        }).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/ngroborocks/Jarvis",
            "X-Title": "Jarvis v5 dataset generation",
        }
        rate_limit_retries = 0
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
                    raise harness.TeacherAPIError(str(data["error"]))
                return data["choices"][0]["message"], (data.get("usage") or {})
            except urllib.error.HTTPError as e:
                if e.code in (401, 402, 403):
                    raise harness.TeacherCreditError(
                        f"HTTP {e.code} {e.reason} (OpenRouter credit/auth)")
                if e.code == 429:
                    rate_limit_retries += 1
                    if rate_limit_retries > self.MAX_429_RETRIES:
                        raise harness.TeacherAPIError(
                            f"429 rate-limited {rate_limit_retries} times, giving up")
                    wait = min(2 ** rate_limit_retries, 60)
                    print(f"[v5-client] 429 rate limited, backing off {wait}s "
                          f"(retry {rate_limit_retries}/{self.MAX_429_RETRIES})")
                    time.sleep(wait)
                    continue
                err = f"HTTP {e.code} {e.reason}"
            except Exception as e:  # noqa: BLE001
                err = str(e)
            consecutive += 1
            print(f"[v5-client] failure {consecutive} (attempt {attempts}): {err}")
            if consecutive >= config.API_RETRY_CONSECUTIVE:
                if attempts > 2 * config.API_RETRY_CONSECUTIVE:
                    raise harness.TeacherAPIError(f"API exhausted: {err}")
                print(f"[v5-client] waiting {config.API_RETRY_WAIT_S}s before retry")
                time.sleep(config.API_RETRY_WAIT_S)
                consecutive = 0


_TOOL_ARG_HINT = {
    "screen_locate": "query", "screen_click": "element_id",
    "screen_verify": "expected", "window_focus": "app",
}


class MockClient:
    """Zero-network stand-in for --mock-teacher / --dry-run smoke testing.
    Deterministically drives the IDEAL path for a task (call every
    expected_tools entry in order with plausible args, then a final reply
    matching the task's behavior) so the full gen -> grade -> bank pipeline
    can be exercised without spending a cent."""

    def __init__(self):
        self._task: dict | None = None
        self._turn = 0

    def set_task(self, task: dict) -> None:
        self._task = task
        self._turn = 0

    def _mock_args(self, tool: str) -> dict:
        task = self._task
        setup = task.get("setup") or {}
        if tool == "window_focus":
            return {"app": setup.get("app", "")}
        if tool == "screen_locate":
            return {"query": task["prompt"]}
        if tool == "screen_click":
            return {"element_id": setup.get("target_element") or "el_1"}
        if tool == "screen_verify":
            return {"expected": "the requested state"}
        if tool == "app_open":
            return {"name": task["prompt"]}
        arg = harness.TOOL_ARG.get(tool)
        return {arg: "mock value"} if arg else {}

    def chat(self, model: str, messages: list, tools: list) -> tuple[dict, dict]:
        task = self._task
        expected = task.get("expected_tools") or []
        usage = {"prompt_tokens": 40, "completion_tokens": 15, "cost": 0.0}
        if self._turn < len(expected):
            tool = expected[self._turn]
            self._turn += 1
            msg = {"role": "assistant", "content": None,
                  "tool_calls": [{"id": f"mock_{self._turn}",
                                  "function": {"name": tool,
                                              "arguments": json.dumps(
                                                  self._mock_args(tool))}}]}
            return msg, usage
        behavior = task.get("behavior", "action")
        if behavior == "clarify":
            text = "Which one did you mean, sir?"
        elif behavior == "honest_failure":
            text = "I couldn't do that, sir — it isn't there."
        else:
            text = "Done, sir."
        msg = {"role": "assistant", "content": text, "tool_calls": None}
        return msg, usage
