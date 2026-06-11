"""
Local tool-calling brain (Brain Routing v2, option A — see CLAUDE.md).

Closes the chat↔commands disconnect: every utterance that misses the keyword
fast path lands here WITH the safe tool registry attached as Ollama function
schemas. The local model either replies in persona (plain chat) or returns
tool calls; we execute them through tools.registry — so every existing gate
still holds mechanically:

  - gated tools (web_search/ai_search) are NOT in the schema list, and even if
    the model hallucinated one, registry.run() without allow_gated refuses;
  - rule #8 / rule #2 are enforced inside the tools themselves;
  - the model only ever REQUESTS an action — it executes nothing directly.

Flow: chat(tools=schemas) → if tool_calls: execute each (cap _MAX_CALLS),
append role:"tool" results, ask the model once more for the spoken wrap-up.
Any failure anywhere falls back to plain llm.think() so a broken tool loop can
never make Jarvis mute. Exchanges are recorded into the same working memory +
journal as normal chat (llm.record_exchange).
"""

import json
import re

from brain import llm
from tools import registry

# Tools the local model may call. Conservative whitelist: read-only or
# window/app actions a misfire can't make destructive. Deliberately ABSENT:
# web_search/ai_search (rule #6 explicit-trigger only), launch_app (arbitrary
# command lines), inject_* (typing into apps), file_read/summarize (chat
# triggers cover them), anything that spends money.
_SAFE_TOOLS = (
    "app_open", "browser_tab", "window_list", "window_minimize",
    "window_restore", "window_maximize", "window_focus", "window_close",
    "file_search", "file_open", "file_read", "folder_list", "screen_capture",
    "obs_start_stream", "obs_stop_stream", "obs_scene",
)

# Which argument name each tool expects (registry tools take one positional).
_ARG_NAME = {
    "app_open": "name", "browser_tab": "url",
    "window_minimize": "title", "window_restore": "title",
    "window_maximize": "title", "window_focus": "title",
    "window_close": "title",
    "file_search": "query", "file_open": "path", "file_read": "path",
    "folder_list": "path", "obs_scene": "name",
}

_MAX_CALLS = 3            # per turn — a confused model can't rampage

# Search tools are GATED (rule #6). The gate here is DETERMINISTIC and
# utterance-level, not model judgment: these schemas are only attached — and
# only executable — on turns where the user's own words show search intent.
# A turn without these words physically cannot reach the web.
_SEARCH_TOOLS = ("web_search", "ask_grok", "ask_gemini")
_SEARCH_INTENT = re.compile(
    r"\b(search|query|look\s*up|google|web|internet|online|latest|news|"
    r"research|find out|grok|gemini)\b", re.I)

_AGENT_SYS = (
    llm.PERSONA + " You can also operate the computer with the provided "
    "tools. You ARE installed on the user's PC with REAL access through "
    "those tools: you CAN search, list, open and read his files "
    "(file_search, folder_list, file_open, file_read), manage windows, and "
    "open apps and sites — never say you are 'just an AI' or that you "
    "cannot access the computer. Use a tool ONLY when the user asks you to "
    "DO something (open, close, minimize, restore, focus, find, search, "
    "show). When they are chatting, thanking you, acknowledging, or asking "
    "a question, reply normally and call NO tool. HARD HONESTY RULE: the "
    "tool results in this conversation are the ONLY actions that actually "
    "happened — if you did not call a tool, nothing was done, so NEVER "
    "claim you opened, added, removed, searched, or changed anything. If "
    "you lack a tool for a request, say you can't do that yet. Never invent "
    "tool names, never mention tools by name — just speak outcomes. After "
    "acting, confirm briefly."
)

# Alignment-reflex refusals ("as an AI I can't access your files") — wrong
# here: the tools ARE real access. One forceful retry usually snaps it out.
_REFUSAL_RE = re.compile(
    r"(as an ai|i (cannot|can't|am unable to) (access|open|browse|see|reach)|"
    r"i (don't|do not) have (direct |the )?(access|ability)|"
    r"no access to your (files|computer))", re.I)

# Acknowledgements / fillers never reach the tool loop at all (a small model
# sometimes fires a pointless tool on "thanks" — deterministic guard).
_SMALLTALK = ("thanks", "thank you", "ok", "okay", "cool", "nice", "got it",
              "great", "good job", "well done", "never mind", "nevermind",
              "yes", "no", "yeah", "nope", "sure", "alright", "all right")


def _is_smalltalk(text: str) -> bool:
    t = text.strip().lower().rstrip(".!? ")
    return any(t == s or t.startswith(s + " ") and len(t) < len(s) + 20
               for s in _SMALLTALK)


def _schemas(search_ok: bool) -> list[dict]:
    out = []
    for name in _SAFE_TOOLS:
        tool = registry.get(name)
        if tool is None:
            continue
        arg = _ARG_NAME.get(name)
        desc = tool.description or name
        if name == "browser_tab":
            desc = ("Open a new browser tab. url may be a URL, a site name, "
                    "or search terms (a search results tab opens).")
        params = {"type": "object", "properties": {}, "required": []}
        if arg:
            params["properties"][arg] = {
                "type": "string",
                "description": f"{arg} for {name}",
            }
            if name not in ("browser_tab",):          # url is optional
                params["required"] = [arg]
        out.append({"type": "function",
                    "function": {"name": name, "description": desc,
                                 "parameters": params}})
    if search_ok:                                     # rule #6 turn gate open
        for name, desc in (
                ("web_search", "Search the web and return a short factual "
                               "answer (free)."),
                ("ask_grok", "Ask Grok (web-grounded AI) — best for current "
                             "events, markets, deep questions."),
                ("ask_gemini", "Ask Gemini (web-grounded AI) — quick "
                               "research questions.")):
            out.append({"type": "function", "function": {
                "name": name, "description": desc,
                "parameters": {"type": "object", "properties": {
                    "query": {"type": "string", "description": "the question"}},
                    "required": ["query"]}}})
    return out


def _sanitize_url(url: str, user_text: str) -> str:
    """Anti-rickroll: the model may only open a URL whose domain the USER
    actually mentioned (or a known site). A hallucinated link — famously
    youtube.com/dQw4w9WgXcQ for 'open a new page' — becomes a blank tab."""
    u = (url or "").strip()
    if not u or u == "about:blank":
        return ""
    t = user_text.lower()
    host = re.sub(r"^https?://(www\.)?", "", u.lower()).split("/")[0]
    base = host.split(".")[0]
    if base and (base in t or host in t):
        return u
    # bare site names ("youtube") are fine if the user said them
    if "://" not in u and "." not in u and u.lower() in t:
        return u
    print(f"[agent] dropped un-requested url {u!r} (not in user text)")
    return ""


def _execute(name: str, args: dict, search_ok: bool = False,
             user_text: str = "") -> str:
    """Run one requested tool through the registry (gates intact)."""
    if name == "browser_tab" and isinstance(args, dict):
        args = {"url": _sanitize_url(str(args.get("url") or ""), user_text)}
    # Gated search tools: executable ONLY on a search-intent turn (rule #6).
    if name in _SEARCH_TOOLS:
        if not search_ok:
            return "(search is not available on this turn)"
        q = str((args or {}).get("query")
                or next(iter((args or {}).values()), "")).strip()
        if not q:
            return "(missing query)"
        try:
            if name == "web_search":
                return str(registry.run("web_search", q, allow_gated=True))
            provider = "grok" if name == "ask_grok" else "gemini"
            return str(registry.run("ai_search", q, provider=provider,
                                    allow_gated=True))
        except registry.ToolError as e:
            return f"(search failed: {e})"

    tool = registry.get(name)
    if name not in _SAFE_TOOLS or tool is None:
        return f"(tool {name!r} is not available)"
    arg_name = _ARG_NAME.get(name)
    try:
        if arg_name:
            value = args.get(arg_name) if isinstance(args, dict) else None
            if not value and isinstance(args, dict) and args:
                value = next(iter(args.values()))      # model used a wrong key
            value = str(value).strip() if value else ""
            if value:
                if name == "window_close":
                    # Risky -> stage behind the confirm gate; the question
                    # becomes the tool result, and the user's next "yes"
                    # resolves it in the voice loop.
                    from tools import confirm
                    return confirm.stage(
                        f"Closing the {value} window",
                        lambda v=value: str(registry.run("window_close", v)))
                return str(registry.run(name, value))
            if name == "browser_tab":
                return str(registry.run(name))
            return f"(missing {arg_name} for {name})"
        return str(registry.run(name))
    except registry.ToolError as e:
        return f"(failed: {e})"
    except Exception as e:                        # tool bug ≠ dead turn
        return f"(failed: {type(e).__name__}: {e})"


# Smart lane (CLAUDE.md Brain Routing): genuinely complex questions go to a
# web-grounded frontier model (Grok) for human-grade reasoning. Deterministic
# heuristic, never action requests; JARVIS_SMART_LANE=off keeps it all local.
import os as _os
_SMART_LANE = _os.getenv("JARVIS_SMART_LANE", "grok").strip().lower()
_ACTION_WORDS = ("open", "close", "minimize", "maximize", "restore", "focus",
                 "switch", "tab", "window", "launch", "start", "find my",
                 "screenshot", "stream")


def _wants_smart_lane(text: str) -> bool:
    if _SMART_LANE in ("off", "0", "no", "false"):
        return False
    t = text.lower()
    if any(w in t for w in _ACTION_WORDS):
        return False                              # actions stay local
    if len(text.split()) < 9:
        return False
    try:
        from tools import search_router
        return search_router.is_complex(text)
    except Exception:
        return False


def _ask_claude(question: str) -> str | None:
    """Smart-lane backstop: one-shot question to the signed-in Claude CLI —
    runs on Neil's Claude subscription (no API key, no extra bill). Used only
    when Grok and Gemini are both unavailable. Returns None on any failure."""
    import subprocess
    from agents import config as acfg
    from security.paths import assert_safe_workdir, check_command_safety
    model = _os.getenv("JARVIS_SMART_CLAUDE_MODEL", "claude-sonnet-4-6")
    cmd = [acfg.CLAUDE_BIN, "-p",
           "Answer in at most three spoken sentences, no markdown: " + question,
           "--output-format", "json", "--model", model, "--max-turns", "1"]
    try:
        assert_safe_workdir(acfg.CLAUDE_WORKDIR)
        check_command_safety(cmd)
        _os.makedirs(acfg.CLAUDE_WORKDIR, exist_ok=True)
        proc = subprocess.run(cmd, cwd=acfg.CLAUDE_WORKDIR,
                              capture_output=True, text=True, timeout=90)
        data = json.loads(proc.stdout)
        if data.get("is_error"):
            return None
        out = (data.get("result") or "").strip()
        return out[:600] or None
    except Exception as e:
        print(f"[agent] claude backstop failed: {type(e).__name__}: {e}")
        return None


def _smart_answer(text: str) -> str | None:
    """Escalation chain for complex questions (Neil's order):
    Grok -> Gemini -> Claude CLI (subscription) -> None (caller goes local).
    NOTE: each step sends the utterance to that cloud provider."""
    for provider in ("grok", "gemini"):
        try:
            from tools import ai_search
            if not ai_search.has_key(provider):
                continue
            reply = registry.run("ai_search", text, provider=provider,
                                 allow_gated=True)
            print(f"[agent] smart lane: {provider} answered")
            return reply
        except Exception as e:
            print(f"[agent] smart lane {provider} unavailable: {e}")
    reply = _ask_claude(text)
    if reply:
        print("[agent] smart lane: claude (subscription) answered")
        return reply
    return None


def respond(user_text: str) -> str:
    """One turn: chat OR act via tools. Falls back to llm.think on any error."""
    import ollama

    if _is_smalltalk(user_text):
        return llm.think(user_text)               # pure chat lane, no tools

    if _wants_smart_lane(user_text):
        reply = _smart_answer(user_text)
        if reply:
            llm.record_exchange(user_text, reply)
            return reply
        print("[agent] smart lane exhausted — answering locally")

    search_ok = bool(_SEARCH_INTENT.search(user_text))

    with llm._mem_lock:
        msgs = list(llm.messages)
    msgs[0] = {"role": "system", "content": _AGENT_SYS}
    msgs.append({"role": "user", "content": user_text})

    try:
        resp = ollama.chat(model=llm.MODEL, messages=msgs,
                           tools=_schemas(search_ok))
        msg = resp["message"]
        calls = list(msg.get("tool_calls") or [])

        if not calls:
            reply = (msg.get("content") or "").strip() or "Sir?"
            if _REFUSAL_RE.search(reply):
                # It denied having computer access — false. Retry once with a
                # direct reminder; take whatever the retry produces.
                print("[agent] refusal reflex detected — retrying with nudge")
                msgs.append({"role": "assistant", "content": reply})
                msgs.append({"role": "user", "content":
                             "You DO have real access via your tools "
                             "(file_search, folder_list, file_open, "
                             "file_read, app_open...). Do the request now "
                             "using them, or say plainly you lack a tool "
                             "for it."})
                resp = ollama.chat(model=llm.MODEL, messages=msgs,
                                   tools=_schemas(search_ok))
                msg = resp["message"]
                calls = list(msg.get("tool_calls") or [])
            if not calls:
                reply = (msg.get("content") or "").strip() or "Sir?"
                llm._publish_stats(resp)
                llm.record_exchange(user_text, reply)
                return reply

        # Execute the requested tools (capped), then get the spoken wrap-up.
        actions: list[str] = []
        msgs.append({"role": "assistant",
                     "content": msg.get("content") or "",
                     "tool_calls": calls[:_MAX_CALLS]})
        for call in calls[:_MAX_CALLS]:
            fn = call.get("function") or {}
            name = (fn.get("name") or "").strip()
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            result = _execute(name, args, search_ok=search_ok,
                              user_text=user_text)
            print(f"[agent] {name}({args}) -> {result[:70]}")
            try:
                from ui import state_bus
                state_bus.event(f"agent: {name} {str(args)[:24]}")
            except Exception:
                pass
            actions.append(result)
            msgs.append({"role": "tool", "content": result})

        final = ollama.chat(model=llm.MODEL, messages=msgs)
        llm._publish_stats(final)
        reply = (final["message"].get("content") or "").strip()
        if not reply:                              # model went quiet — use results
            reply = " ".join(a for a in actions if a) or "Done, sir."
        llm.record_exchange(user_text, reply)
        return reply

    except Exception as e:
        print(f"[agent] tool loop unavailable ({type(e).__name__}: {e}) — "
              f"falling back to plain chat")
        return llm.think(user_text)
