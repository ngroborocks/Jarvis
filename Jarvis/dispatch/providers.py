"""BrainProvider abstraction — the plan-return contract every planning brain obeys.

CLAUDE.md parks this as "the BrainProvider abstraction" to be extended with an
OpenRouterProvider; nothing under that name existed in code, so this module
IS the abstraction. It reuses the feat/skill-research contract as-is:

    prompt  = skillresearch.plan.build_prompt(utterance, snippets, tools, arg_names)
    raw     = provider._complete(prompt)              # the only provider-specific step
    plan    = skillresearch.plan.parse_and_validate(raw, tools, arg_names)

A provider returns a schema-validated JSON plan (list of {"name", "args"}
over the REAL tool names + argument names passed in) or None. It never
executes a tool: nothing in this module imports tools.registry, and there
is no code path from a provider to registry.run. The local dispatcher stages
the plan behind confirm, executes it, and the honesty chokepoint verifies —
exactly as skill research does today.

Providers that send the utterance off-machine set `egress = True`, and their
`plan()` refuses (CloudNotAuthorized) unless JARVIS_CLOUD is on — so with the
flag off, no request can leave the machine through this module even if a
caller holds a provider object.

  OllamaProvider      local daemon, egress=False (OLLAMA_HOST_URL /api/generate)
  AnthropicProvider   the existing signed-in Claude CLI one-shot (skillresearch.plan._call_claude)
  OpenRouterProvider  STUB in this dispatch: full contract, injectable transport,
                      no working API call — the default transport returns None
                      and records last_error="stub: no transport".
"""
from __future__ import annotations

import json
import os
import urllib.request
from abc import ABC, abstractmethod

from skillresearch import plan as _plan


class CloudNotAuthorized(RuntimeError):
    """An egress provider was asked to plan while JARVIS_CLOUD is off, or a
    cloud hop was attempted without an explicit trigger / confirm."""


def _cloud_enabled() -> bool:
    from router.orchestrate import cloud_enabled   # single definition of the flag
    return cloud_enabled()


class BrainProvider(ABC):
    name: str = "abstract"
    egress: bool = False           # True: the prompt leaves this machine
    last_error: str | None = None

    def plan(self, utterance: str, tools: tuple, arg_names: dict,
             snippets: list[dict] | tuple = ()) -> list[dict] | None:
        """Validated plan or None. Never executes anything."""
        if self.egress and not _cloud_enabled():
            raise CloudNotAuthorized(
                f"{self.name}: JARVIS_CLOUD is off — no request may leave the machine")
        self.last_error = None
        prompt = _plan.build_prompt(utterance, list(snippets), tools, arg_names)
        try:
            raw = self._complete(prompt)
        except Exception as e:  # noqa: BLE001 — a provider failure is a None plan
            self.last_error = f"{type(e).__name__}: {e}"
            return None
        return _plan.parse_and_validate(raw, tools, arg_names)

    @abstractmethod
    def _complete(self, prompt: str) -> str | None:
        """Raw model text for `prompt`, or None."""

    def describe(self) -> dict:
        return {"name": self.name, "egress": self.egress,
                "model": getattr(self, "model", None)}


class OllamaProvider(BrainProvider):
    name = "ollama"
    egress = False

    def __init__(self, model: str | None = None, host: str | None = None,
                 timeout: float = 120.0):
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen3:30b-a3b")
        self.host = (host or os.getenv("OLLAMA_HOST_URL", "http://localhost:11434")).rstrip("/")
        self.timeout = timeout

    def _complete(self, prompt: str) -> str | None:
        body = json.dumps({"model": self.model, "prompt": prompt, "stream": False,
                           "options": {"temperature": 0.1}}).encode("utf-8")
        req = urllib.request.Request(self.host + "/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return (json.load(r).get("response") or "").strip() or None


class AnthropicProvider(BrainProvider):
    """The smart lane's existing Claude CLI one-shot (subscription, no API key)."""
    name = "anthropic-cli"
    egress = True

    def __init__(self, model: str | None = None):
        self.model = model or os.getenv("JARVIS_SMART_CLAUDE_MODEL", "claude-sonnet-4-6")

    def _complete(self, prompt: str) -> str | None:
        return _plan._call_claude(prompt)


class OpenRouterProvider(BrainProvider):
    """STUB: implements the plan-return contract; the HTTP call is not built.

    `transport(prompt, model, api_key) -> str | None` is injectable so the
    contract is testable now and the real OpenAI-compatible call
    (POST https://openrouter.ai/api/v1/chat/completions) can be dropped in
    later without touching callers. The default transport does nothing and
    records why, so plan() -> None and the dispatcher falls through to its
    honest "I can't do that yet" path.
    """
    name = "openrouter"
    egress = True
    BASE_URL = "https://openrouter.ai/api/v1"

    def __init__(self, model: str | None = None, api_key: str | None = None,
                 transport=None):
        self.model = model or os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
        self.api_key = api_key if api_key is not None else os.getenv("OPENROUTER_API_KEY", "")
        self._transport = transport

    def _complete(self, prompt: str) -> str | None:
        if self._transport is None:
            self.last_error = "stub: no transport (OpenRouter HTTP call not implemented in this dispatch)"
            return None
        if not self.api_key:
            self.last_error = "no OPENROUTER_API_KEY"
            return None
        return self._transport(prompt, self.model, self.api_key)


def default_cloud_provider() -> BrainProvider:
    """The provider the cloud tier uses: OpenRouter (stub) by default, the
    Claude CLI when JARVIS_CLOUD_PROVIDER=anthropic."""
    which = os.getenv("JARVIS_CLOUD_PROVIDER", "openrouter").strip().lower()
    return AnthropicProvider() if which == "anthropic" else OpenRouterProvider()
