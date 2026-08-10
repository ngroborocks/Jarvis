"""
AI web search via Gemini or Grok (Phase 3B+).

For COMPLEX queries (see tools/search_router.py) we want a web-grounded model that
can compare, reason, and use fresh information — something DuckDuckGo's static
instant-answers can't do. Two providers, selected by AI_SEARCH_PROVIDER:

  - "gemini" : Google Gemini with the built-in google_search grounding tool.
  - "grok"   : xAI Grok with live search (OpenAI-compatible chat completions).

Both are called over plain HTTPS with stdlib urllib — NO third-party SDK, so this
adds no dependency and stays consistent with the rest of the tool layer. Keys come
from .env. If the selected provider has no key, callers fall back to DuckDuckGo.

GATED (rule #6): registered with gated=True, runnable only via an explicit search
trigger (the voice loop sets allow_gated=True). [FLAG — verify endpoints/models
on hardware; model names are configurable in tools/config.py.]
"""

import json
import time
import urllib.error
import urllib.request

from tools import config, registry

_SYS = ("You are a concise voice-assistant search tool. Answer the user's query "
        "factually in at most three spoken sentences. No markdown, no lists.")

# Session health: a provider that just failed (no credits, 403, network) is
# marked dead for a cooldown so every later turn fails FAST instead of paying
# a ~25s HTTP timeout, and so brain/agent.py's live-data guard can know that
# no working live source exists (it must then say "I can't check that" rather
# than let the local model fabricate current data — Neil priority 2).
_DEAD_FOR_S = 600.0
_dead_until: dict[str, float] = {}


def _mark_dead(provider: str) -> None:
    _dead_until[provider] = time.time() + _DEAD_FOR_S
    print(f"[ai_search] {provider} marked unavailable for {_DEAD_FOR_S:.0f}s")


class NoProviderKey(registry.ToolError):
    """Raised when the selected AI search provider has no API key configured."""


def _http_json(url: str, payload: dict, headers: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def _gemini_error(e: Exception) -> str:
    """Turn a Gemini request failure into a clear spoken-friendly message,
    flagging the common 'AQ.' key not-activated case."""
    body = ""
    code = None
    if isinstance(e, urllib.error.HTTPError):
        code = e.code
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            body = ""
    blob = f"{body} {e}".lower()
    if code in (401, 403) or "suspend" in blob or "api key not valid" in blob or "permission" in blob:
        prefix = "AQ." if config.GEMINI_API_KEY.startswith("AQ.") else ""
        hint = (" Your new AQ. key may not be activated yet — try an AIza key "
                "from aistudio.google.com/app/apikey." if prefix else
                " Check the key at aistudio.google.com/app/apikey.")
        return f"Gemini rejected the API key (HTTP {code or 'auth'})." + hint
    return f"Gemini search failed: {e}"


def _gemini(query: str) -> str:
    if not config.GEMINI_API_KEY:
        raise NoProviderKey("no GEMINI_API_KEY configured")
    # Auth via the x-goog-api-key header (current Gemini docs), NOT the legacy
    # ?key= query param. The new "AQ." prefixed keys generally only work through
    # the header; AIza keys work either way, so the header is strictly safer.
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{config.GEMINI_MODEL}:generateContent")
    headers = {"x-goog-api-key": config.GEMINI_API_KEY}
    payload = {
        "system_instruction": {"parts": [{"text": _SYS}]},
        "contents": [{"parts": [{"text": query}]}],
        "tools": [{"google_search": {}}],          # web grounding
    }
    try:
        data = _http_json(url, payload, headers)
        parts = data["candidates"][0]["content"]["parts"]
        return " ".join(p.get("text", "") for p in parts).strip()[:600]
    except Exception as e:
        _mark_dead("gemini")
        raise registry.ToolError(_gemini_error(e)) from e


def _grok(query: str) -> str:
    if not config.GROK_API_KEY:
        raise NoProviderKey("no GROK_API_KEY / XAI_API_KEY configured")
    url = "https://api.x.ai/v1/chat/completions"
    # NOTE: xAI retired the old "search_parameters" Live Search (HTTP 410,
    # confirmed 2026-06-10) — web grounding now lives in their Agent Tools
    # API. Plain chat completion still works; grok-4 answers from its own
    # knowledge. Wire the Agent Tools API later if live grounding is needed.
    payload = {
        "model": config.GROK_MODEL,
        "messages": [{"role": "system", "content": _SYS},
                     {"role": "user", "content": query}],
        "stream": False,
    }
    try:
        data = _http_json(url, payload,
                          {"Authorization": f"Bearer {config.GROK_API_KEY}"})
        return data["choices"][0]["message"]["content"].strip()[:600]
    except urllib.error.HTTPError as e:
        # Surface xAI's actual error body — a bare "410 Gone" hid the real
        # cause once (a credit-less team). The body names it plainly.
        _mark_dead("grok")
        try:
            body = e.read().decode("utf-8", errors="ignore")[:200]
        except Exception:
            body = ""
        if "credit" in body.lower() or "license" in body.lower():
            raise registry.ToolError(
                "Grok's API needs credits on your xAI team (separate from "
                "Grok Pro) — console.x.ai.") from e
        raise registry.ToolError(f"Grok search failed: HTTP {e.code} {body}") from e
    except Exception as e:
        _mark_dead("grok")
        raise registry.ToolError(f"Grok search failed: {e}") from e


_PROVIDERS = {"gemini": _gemini, "grok": _grok}


def has_key(provider: str | None = None) -> bool:
    """True if the (selected) provider has an API key available."""
    p = (provider or config.AI_SEARCH_PROVIDER)
    if p == "gemini":
        return bool(config.GEMINI_API_KEY)
    if p == "grok":
        return bool(config.GROK_API_KEY)
    return False


def available(provider: str | None = None) -> bool:
    """True if the provider has a key AND hasn't recently failed (cooldown)."""
    p = (provider or config.AI_SEARCH_PROVIDER)
    if not has_key(p):
        return False
    return time.time() >= _dead_until.get(p, 0.0)


def live_search_available() -> bool:
    """True if ANY web-grounded provider can plausibly answer right now.
    The live-data guard in brain/agent.py uses this: when False, Jarvis must
    say it can't check live info instead of guessing."""
    return any(available(p) for p in _PROVIDERS)


def _ai_search(query: str, provider: str | None = None) -> str:
    if not query or not query.strip():
        raise registry.ToolError("ai_search: empty query")
    p = (provider or config.AI_SEARCH_PROVIDER)
    if p in ("", "none", "off", "disabled"):
        raise registry.ToolError(
            "AI search is switched off (AI_SEARCH_PROVIDER=none).")
    fn = _PROVIDERS.get(p)
    if fn is None:
        raise registry.ToolError(f"unknown AI search provider: {p!r}")
    return fn(query)


# GATED — rule #6.
registry.register("ai_search", _ai_search, gated=True,
                  description="GATED AI web search via Gemini/Grok (explicit trigger only).")
