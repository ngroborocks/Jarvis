"""
The loggable smart-lane dispatcher (Task 2).

Routes an incoming request through the configured main-brain instruct model using
the EXISTING tool registry + safe allowlist (the "smart lane"), captures the
routing decision (chosen skill/tool, an estimated confidence, the alternatives
the model also proposed, and the tool calls made), and writes one structured
record to the vault dispatch log. No new skill behaviour — the big model is just
the thing doing the routing/tool-selection.

It does NOT replace brain/agent.py and does NOT edit it; it reuses
`brain.agent._SAFE_TOOLS`/`_ARG_NAME` (read-only via dispatch.safe_tools) and the
shared tool registry. Gates stay intact: gated tools are never put in the schema
list and execution never passes allow_gated=True, so a routing decision can never
trip a gated/network/account action.

Confidence: Ollama tool-calling exposes no probability, so confidence is an
ESTIMATE (documented heuristic), not a model score — recorded so later labelling
can calibrate it. When the model chooses no tool (plain chat) it is left as the
placeholder None.

The model call is injectable (`chat_fn`) so the dispatcher is fully testable
offline without Ollama or a 14B model.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tools import registry
from dispatch import log as dispatch_log
from dispatch import safe_tools
from dispatch.model_config import MAIN_BRAIN, MODEL_ID

_ROUTING_SYS = (
    "You are the routing brain for a voice assistant. Decide whether the user's "
    "request needs a tool and, if so, call the single most appropriate one. If "
    "it is just conversation, answer briefly and call no tool. Never invent tool "
    "names."
)


@dataclass
class DispatchResult:
    raw_request: str
    chosen_skill: str
    confidence: float | None
    alternatives_considered: list[str]
    tool_calls_made: list[dict]
    model_id: str
    reply_text: str = ""
    record: dict = field(default_factory=dict)


# --- model call (injectable) -------------------------------------------------
def _ollama_chat(messages: list[dict], tools: list[dict]) -> dict:
    """Real call to the configured main brain. Imported lazily so tests that
    inject a fake chat_fn never need Ollama installed/running."""
    import ollama
    return ollama.chat(model=MAIN_BRAIN.model, messages=messages,
                       tools=tools, options=MAIN_BRAIN.ollama_options())


# --- schema building (model-facing safe tools only) --------------------------
def _schemas() -> list[dict]:
    out = []
    for name in safe_tools.SAFE_TOOLS:
        if name in safe_tools.MODEL_FACING_EXCLUDE:
            continue
        tool = registry.get(name)
        if tool is None:
            continue
        if tool.gated:                     # belt-and-braces: never offer a gated tool
            continue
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


def _estimate_confidence(tool_calls: list[dict]) -> float | None:
    """Placeholder-grade ESTIMATE (Ollama exposes no probability).

    Heuristic: a single decisive tool call scores high; extra competing calls
    lower it. Plain chat (no tool) -> None placeholder. Documented as an estimate,
    not a real model score — recorded so later labelling can recalibrate it.
    """
    if not tool_calls:
        return None
    score = 0.8 - 0.15 * (len(tool_calls) - 1)
    return round(max(0.1, min(0.95, score)), 2)


def route(raw_request: str, *, chat_fn=None, persona: bool = True) -> DispatchResult:
    """Route one request through the main brain and log the decision.

    chat_fn(messages, tools) -> ollama-style response dict; defaults to the real
    configured main brain. Logging is deterministic (the dispatcher writes the
    record); the model is not asked to log.
    """
    chat_fn = chat_fn or _ollama_chat
    system = _ROUTING_SYS
    if persona:
        try:
            from brain.llm import PERSONA            # read-only reuse of persona
            system = PERSONA + " " + _ROUTING_SYS
        except Exception:
            pass
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": raw_request}]

    try:
        resp = chat_fn(messages, _schemas())
    except Exception as e:
        # Routing must never crash the caller; record the failure as a chat
        # outcome with no tool, so the corpus still captures the attempt.
        resp = {"message": {"content": f"(routing error: {e})"}}

    tool_calls = _parse_tool_calls(resp)
    names = [c["name"] for c in tool_calls]
    chosen = names[0] if names else "chat"
    alternatives = names[1:]                       # other tools the model proposed
    confidence = _estimate_confidence(tool_calls)
    reply_text = ((resp or {}).get("message", {}) or {}).get("content", "") or ""

    record = dispatch_log.make_record(
        raw_request, chosen,
        confidence=confidence,
        alternatives_considered=alternatives,
        tool_calls_made=tool_calls,
        model_id=MODEL_ID,
    )
    # Deterministic, append-only log write (local; never a gated action).
    dispatch_log.dispatch_log_append(record)

    return DispatchResult(
        raw_request=raw_request, chosen_skill=chosen, confidence=confidence,
        alternatives_considered=alternatives, tool_calls_made=tool_calls,
        model_id=MODEL_ID, reply_text=reply_text, record=record)
