"""
The loggable smart-lane dispatcher (Tasks 2 + 3).

Routes an incoming request through the configured qwen3:14b main brain using the
EXISTING tool registry + safe allowlist (the "smart lane"), captures the routing
decision, and writes one structured record to the vault dispatch log. No new
skill behaviour — the big model is just the thing doing routing/tool-selection.

Three guarantees this module adds:

  * Task 3 — open/launch/start X is a DETERMINISTIC launch fast-path to the local
    `app_open` tool; it never reaches web search. web_search is gated, so it is
    never even offered to the model, and search only fires on explicit search
    intent. ("open OBS" -> launch, not search.)
  * Task 2 — every tool/skill name the model emits is VALIDATED against the
    registry + safe set BEFORE it is treated as the chosen action; an invalid
    name triggers one retry with an error message so the model can correct itself
    rather than failing silently.
  * Task 1 — qwen3 thinking is OFF by default (fast routing); the dispatcher can
    set thinking ON per-request for complex reasoning.

It does NOT replace or edit brain/agent.py: it reuses `brain.agent._SAFE_TOOLS`/
`_ARG_NAME` (read-only via dispatch.safe_tools) and the shared registry. Gates
stay intact: gated tools are never offered and execution never passes
allow_gated=True. The model call is injectable (`chat_fn`) for offline tests.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from tools import registry
from dispatch import log as dispatch_log
from dispatch import safe_tools
from dispatch.model_config import MAIN_BRAIN, MODEL_ID

_ROUTING_SYS = (
    "You are the routing brain for a voice assistant. Decide whether the user's "
    "request needs a tool and, if so, call the single most appropriate one. To "
    "open, launch, or start an application use the app-launch tool, never a web "
    "search or a browser tab. If it is just conversation, answer briefly and call "
    "no tool. Never invent tool names — only use the tools provided."
)

# Task 3 — launch intent. "open/launch/start/run <target>" goes to app_open.
_LAUNCH_RE = re.compile(
    r"^(?:please\s+|hey\s+jarvis[,!.\s]+)*"
    r"(?:open|launch|start|run|fire\s+up|boot\s+up|bring\s+up|pull\s+up)\s+"
    r"(?:the\s+|my\s+|up\s+)?(?P<target>.+?)[.!?]*$", re.I)
# Explicit search intent — the ONLY thing that may reach web search downstream.
_SEARCH_RE = re.compile(
    r"\b(search|google|look\s*up|web\s*search|on\s+the\s+(web|internet)|"
    r"search\s+for)\b", re.I)
# "open X" targets that are services/sites, not local apps — let the model route
# these (kept tiny; the live voice loop has the fuller service map).
_NOT_APPS = {"email", "mail", "gmail", "inbox", "calendar", "schedule",
             "a tab", "a new tab", "a website", "a site", "a url"}

_LAUNCH_TOOL = "app_open"          # the local app-launch tool (tools/desktop.py)


@dataclass
class DispatchResult:
    raw_request: str
    chosen_skill: str
    confidence: float | None
    alternatives_considered: list[str]
    tool_calls_made: list[dict]
    model_id: str
    reply_text: str = ""
    route_kind: str = "model"          # "launch-fastpath" | "model"
    valid: bool = True                 # did the final routing resolve to a valid tool/chat?
    invalid_names: list[str] = field(default_factory=list)
    record: dict = field(default_factory=dict)


# --- model call (injectable) -------------------------------------------------
def _ollama_chat(messages: list[dict], tools: list[dict], think: bool = False) -> dict:
    """Real call to the configured main brain. Imported lazily so tests that
    inject a fake chat_fn never need Ollama installed/running. `think` toggles
    qwen3 reasoning; we also pass it on the prompt as a version-independent
    fallback for ollama clients that don't accept the `think` kwarg."""
    import ollama
    kwargs = dict(model=MAIN_BRAIN.model, messages=messages, tools=tools,
                  options=MAIN_BRAIN.ollama_options())
    try:
        return ollama.chat(think=think, **kwargs)
    except TypeError:
        # Older ollama-python without `think`: the /no_think directive in the
        # system prompt (added in route()) still suppresses reasoning.
        return ollama.chat(**kwargs)


def _call_model(chat_fn, messages, schemas, think):
    """Call chat_fn, tolerating both 3-arg (messages, tools, think) and legacy
    2-arg (messages, tools) signatures so injected test fakes keep working."""
    try:
        return chat_fn(messages, schemas, think)
    except TypeError:
        return chat_fn(messages, schemas)


# --- schema building (model-facing safe tools only) --------------------------
def _model_facing_tools() -> set[str]:
    """The safe, ungated, registered tools the model is allowed to choose."""
    out = set()
    for name in safe_tools.SAFE_TOOLS:
        if name in safe_tools.MODEL_FACING_EXCLUDE:
            continue
        tool = registry.get(name)
        if tool is not None and not tool.gated:
            out.add(name)
    return out


def _schemas() -> list[dict]:
    out = []
    for name in sorted(_model_facing_tools()):
        tool = registry.get(name)
        arg = safe_tools.ARG_NAME.get(name)
        params = {"type": "object", "properties": {}, "required": []}
        if arg:
            params["properties"][arg] = {"type": "string",
                                         "description": f"{arg} for {name}"}
            params["required"] = [arg]
        out.append({"type": "function", "function": {
            "name": name, "description": tool.description or name,
            "parameters": params}})
    return out


def _parse_tool_calls(resp: dict) -> list[dict]:
    msg = (resp or {}).get("message", {}) or {}
    calls = []
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function", {}) or {}
        name = fn.get("name")
        if name:
            calls.append({"name": name, "arguments": fn.get("arguments") or {}})
    return calls


def _validate(names: list[str]) -> tuple[list[str], list[str]]:
    """Split emitted tool names into (valid, invalid) against the safe set."""
    allowed = _model_facing_tools()
    valid = [n for n in names if n in allowed]
    invalid = [n for n in names if n not in allowed]
    return valid, invalid


def _estimate_confidence(tool_calls: list[dict]) -> float | None:
    """Placeholder-grade ESTIMATE (Ollama exposes no probability).

    A single decisive tool call scores high; extra competing calls lower it.
    Plain chat (no tool) -> None placeholder. Recorded so later labelling can
    recalibrate it."""
    if not tool_calls:
        return None
    score = 0.8 - 0.15 * (len(tool_calls) - 1)
    return round(max(0.1, min(0.95, score)), 2)


def _launch_target(text: str) -> str | None:
    """Return the app name for an 'open/launch/start X' request, else None.

    Skips explicit search phrasing and the handful of service words that are not
    local apps, so "open OBS" -> 'OBS' but "search for OBS" / "open my email" do
    not hijack the launch path."""
    t = (text or "").strip()
    if not t or _SEARCH_RE.search(t):
        return None
    m = _LAUNCH_RE.match(t)
    if not m:
        return None
    target = m.group("target").strip().strip("\"'")
    if not target or target.lower() in _NOT_APPS:
        return None
    if target.lower().startswith(("http://", "https://", "www.")):
        return None
    return target


def _log_and_build(raw_request, chosen, *, confidence, alternatives, tool_calls,
                   reply_text, route_kind, valid, invalid_names) -> DispatchResult:
    record = dispatch_log.make_record(
        raw_request, chosen,
        confidence=confidence,
        alternatives_considered=alternatives,
        tool_calls_made=tool_calls,
        model_id=MODEL_ID,
    )
    dispatch_log.dispatch_log_append(record)       # deterministic, append-only, local
    return DispatchResult(
        raw_request=raw_request, chosen_skill=chosen, confidence=confidence,
        alternatives_considered=alternatives, tool_calls_made=tool_calls,
        model_id=MODEL_ID, reply_text=reply_text, route_kind=route_kind,
        valid=valid, invalid_names=invalid_names, record=record)


def route(raw_request: str, *, chat_fn=None, persona: bool = True,
          thinking: bool | None = None, max_retries: int = 1) -> DispatchResult:
    """Route one request through the main brain and log the decision.

    chat_fn(messages, tools, think) -> ollama-style response dict; defaults to the
    real configured main brain. `thinking` overrides the config default per call.
    """
    # --- Task 3: deterministic launch fast-path (never reaches web search) ---
    target = _launch_target(raw_request)
    if target and registry.get(_LAUNCH_TOOL) is not None:
        calls = [{"name": _LAUNCH_TOOL, "arguments": {"name": target}}]
        return _log_and_build(
            raw_request, _LAUNCH_TOOL, confidence=0.95, alternatives=[],
            tool_calls=calls, reply_text="", route_kind="launch-fastpath",
            valid=True, invalid_names=[])

    # --- model route ---------------------------------------------------------
    chat_fn = chat_fn or _ollama_chat
    think = MAIN_BRAIN.resolve_thinking(thinking)
    system = _ROUTING_SYS if think else "/no_think " + _ROUTING_SYS
    if persona:
        try:
            from brain.llm import PERSONA            # read-only reuse of persona
            system = PERSONA + " " + system
        except Exception:
            pass
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": raw_request}]

    tool_calls: list[dict] = []
    invalid_all: list[str] = []
    reply_text = ""
    attempts = 0
    while True:
        try:
            resp = _call_model(chat_fn, messages, _schemas(), think)
        except Exception as e:
            resp = {"message": {"content": f"(routing error: {e})"}}
        tool_calls = _parse_tool_calls(resp)
        reply_text = ((resp or {}).get("message", {}) or {}).get("content", "") or ""
        names = [c["name"] for c in tool_calls]
        valid_names, invalid_names = _validate(names)
        # Task 2: invalid name -> feed an error back so the model can retry.
        if invalid_names and attempts < max_retries:
            attempts += 1
            invalid_all += invalid_names
            messages.append({"role": "assistant",
                             "content": f"(called: {', '.join(names)})"})
            messages.append({
                "role": "tool",
                "content": (f"error: unknown tool name(s) {invalid_names}. "
                            f"Choose ONLY from the provided tools, or reply in "
                            f"plain text with no tool call.")})
            continue
        break

    valid_names, invalid_names = _validate([c["name"] for c in tool_calls])
    invalid_all += [n for n in invalid_names if n not in invalid_all]
    chosen = valid_names[0] if valid_names else "chat"
    alternatives = valid_names[1:]
    confidence = _estimate_confidence([c for c in tool_calls
                                       if c["name"] in set(valid_names)])
    return _log_and_build(
        raw_request, chosen, confidence=confidence, alternatives=alternatives,
        tool_calls=tool_calls, reply_text=reply_text, route_kind="model",
        valid=not (invalid_all and not valid_names), invalid_names=invalid_all)
