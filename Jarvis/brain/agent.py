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

from brain import llm, sanitize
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
    "screen_describe",      # the model's EYES — local VLM reads the screen
    "screen_locate",        # EYES+coords — returns element boxes (read-only)
    "screen_click",         # its HANDS — vision-located click (danger targets
                            # confirm-gate inside the tool)
    "note_add", "note_read",  # real notes — kills the "note added" confab
    "task_add", "task_list", "task_done",  # to-dos in the vault (tasks.md)
    "journal_add", "journal_read",         # dated vault journal (append/read)
    "reminder_add", "reminder_list",       # vault reminders (alerting deferred)
    "flashcard_add", "flashcard_quiz",     # vault flashcard deck (append/review)
    "contact_add", "contact_lookup",       # vault address book (append/lookup)
    "daily_brief",          # read-only morning rollup (news/weather are GATED,
                            # so they are NOT here — reached via explicit triggers)
    "vault_search", "vault_read", "vault_recall",  # tier-three memory, local
                            # file-only reads (no API escalation — see vault_tools)
    "regex_test",           # offline regex sandbox (stdlib re; no network/spend)
    "calculate",            # safe AST arithmetic (no eval; offline)
    "dispatch_status", "skill_list", "usage_report", "self_check",
    "vault_review",         # read-only self-introspection (meta tools)
    "system_stats", "gpu_status", "process_list",  # read-only local telemetry
    "network_info",         # read-only hostname + local IP (no traffic)
    "clipboard_read",       # read clipboard (set is excluded — explicit trigger)
    "obs_start_stream", "obs_stop_stream", "obs_scene",
)

# Which argument name each tool expects (registry tools take one positional).
_ARG_NAME = {
    "app_open": "name", "browser_tab": "url",
    "window_minimize": "title", "window_restore": "title",
    "window_maximize": "title", "window_focus": "title",
    "window_close": "title",
    "file_search": "query", "file_open": "path", "file_read": "path",
    "folder_list": "path", "obs_scene": "name", "screen_click": "target",
    "screen_locate": "query",
    "note_add": "text",
    "task_add": "text", "task_done": "spec",
    "journal_add": "text", "reminder_add": "text", "flashcard_add": "spec",
    "skill_list": "query", "contact_add": "spec", "contact_lookup": "query",
    "calculate": "expr",
    "vault_search": "query", "vault_read": "name", "vault_recall": "query",
    "regex_test": "spec",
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
    "(file_search, folder_list, file_open, file_read), manage windows, "
    "open apps and sites, LOOK AT HIS SCREEN (screen_describe reads what "
    "is currently visible), and CLICK on-screen elements (screen_click "
    "with a description like 'the submit button') — never say you are "
    "'just an AI', that you are text-based, or that you cannot see the "
    "screen or access the computer. For multi-step screen work, look "
    "first, then click one thing at a time. For videos or site content "
    "use browser_tab with the site name plus search words (url='youtube "
    "lofi beats' opens those results) — NEVER invent a full URL or video "
    "link. Use a "
    "tool ONLY when the user asks you to "
    "DO something (open, close, minimize, restore, focus, find, search, "
    "show). When they are chatting, thanking you, acknowledging, or asking "
    "a question, reply normally and call NO tool. HARD HONESTY RULE: the "
    "tool results in this conversation are the ONLY actions that actually "
    "happened — if you did not call a tool, nothing was done, so NEVER "
    "claim you opened, added, removed, searched, or changed anything. If "
    "you lack a tool for a request, say you can't do that yet. Never invent "
    "tool names, never mention tools by name — just speak outcomes. After "
    "acting, confirm briefly. If asked about current real-world facts "
    "(weather, news, prices, scores) you cannot verify, say you can't check "
    "that right now — never invent current numbers."
)

# Alignment-reflex refusals ("as an AI I can't access your files") — wrong
# here: the tools ARE real access. One forceful retry usually snaps it out.
# NOTE the optional adverb: "I cannot DIRECTLY see your screen" slipped past
# this regex on 2026-06-12 and got spoken — keep the (?:\w+ly )? in place.
_REFUSAL_RE = re.compile(
    r"(as an ai|i (cannot|can't|am unable to) (?:\w+ly )?"
    r"(access|open|browse|see|view|read|reach|interact|navigate|click)|"
    r"i (don't|do not) have (direct |the )?(access|ability)|"
    r"no access to your (files|computer|screen)|"
    r"based on the text you (provide|give)|i('| a)?m a text-based)", re.I)

# Acknowledgements / fillers never reach the tool loop at all (a small model
# sometimes fires a pointless tool on "thanks" — deterministic guard).
_SMALLTALK = ("thanks", "thank you", "ok", "okay", "cool", "nice", "got it",
              "great", "good job", "well done", "never mind", "nevermind",
              "yes", "no", "yeah", "nope", "sure", "alright", "all right")


def _is_smalltalk(text: str) -> bool:
    t = text.strip().lower().rstrip(".!? ")
    return any(t == s or t.startswith(s + " ") and len(t) < len(s) + 20
               for s in _SMALLTALK)


# Live-data guard (Neil priority 2, 2026-06-11): questions about CURRENT facts
# (weather, news, prices, scores) must never be answered from model memory —
# the 8B happily fabricated today's temperature when both search providers
# were down. If no web-grounded provider is available, Jarvis says it can't
# check rather than guessing. Topic list is deliberately focused (extend as
# new fabrication cases appear); the LIVE-DATA HONESTY line in _AGENT_SYS is
# the soft second net for phrasings this regex misses.
_LIVE_TOPICS = re.compile(
    r"\b(weather|temperature|temp|forecast|rain(ing)?|snow(ing)?|humidity|"
    r"news|headlines?|stock(s| price)?|share price|crypto|bitcoin|"
    r"price of|exchange rate|scores?|game (last night|tonight|today)|"
    r"traffic)\b", re.I)
_QUESTION_OPENERS = (
    "what", "whats", "what's", "how", "hows", "how's", "is", "are", "will",
    "can", "could", "would", "tell", "check", "any", "give", "who", "whos",
    "who's", "when", "do", "does", "did", "show", "get")
_WAKE_PREFIX = re.compile(r"^(hey|ok|okay|hi|yo|haze)?[,\s]*jarvis[,!.]?\s*", re.I)


def _is_live_data_question(text: str) -> bool:
    t = _WAKE_PREFIX.sub("", text.strip().lower())
    if not _LIVE_TOPICS.search(t):
        return False
    if t.rstrip().endswith("?"):
        return True
    words = re.sub(r"[^a-z' ]", " ", t).split()
    return bool(words) and words[0] in _QUESTION_OPENERS


def _dt(stage: str, **fields) -> None:
    """Record one decision-trace field set. AUTHORIZED PHASE-0 HOOK (H5/H6/H7).

    Additive and inert: it appends to the turn's trace row and returns nothing.
    No caller's control flow, return value, or signature changes because of it,
    and it swallows every error — the trace can never affect a turn."""
    try:
        from dispatch import dtrace
        dtrace.record(stage, **fields)
    except Exception:
        pass


def _tokens(resp: dict) -> dict:
    """Generation counters from an Ollama response (the H14 data).

    Read HERE rather than in brain/llm.py._publish_stats, which already computes
    the same numbers for the HUD and then discards them: llm.py is named in the
    operator's hard-stop list, so this lane reads `resp` directly instead. The
    pure-chat lane (llm.think) therefore reports no tokens — a known, accepted
    gap recorded in V6_PLAN rather than papered over."""
    try:
        ev, ns = resp.get("eval_count") or 0, resp.get("eval_duration") or 0
        return {"eval_count": ev, "prompt_eval_count": resp.get("prompt_eval_count") or 0,
                "tokens_per_sec": round(ev / (ns / 1e9), 1) if ns else None}
    except Exception:
        return {}


def _schemas(search_ok: bool, user_text: str | None = None) -> list[dict]:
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
    if user_text is not None:                         # JARVIS_TOOL_RAG (default off)
        try:
            from tools import tool_rag
            out = tool_rag.filter_schemas(user_text, out)   # no-op with the flag off
        except Exception:
            pass                                      # retrieval failure -> full set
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
    actually mentioned. A hallucinated link — famously youtube.com/dQw4w9WgXcQ
    for 'open a new page' — is dropped (and the caller now REFUSES instead of
    opening a blank tab). Plain SEARCH TERMS ('youtube lofi beats') are NOT
    URLs and can't rickroll — they open a search-results tab, the same thing
    the keyword lane does, so they pass as long as they share a word with the
    user's request (2026-06-12: blocking them caused the about:blank plague)."""
    u = (url or "").strip()
    if not u or u == "about:blank":
        return ""
    t = user_text.lower()
    if "://" not in u and "." not in u:
        words = [w for w in re.findall(r"[a-z0-9']+", u.lower()) if len(w) > 2]
        if not words or any(w in t for w in words):
            return u
        print(f"[agent] dropped search terms {u!r} (nothing from user text)")
        return ""
    host = re.sub(r"^https?://(www\.)?", "", u.lower()).split("/")[0]
    base = host.split(".")[0]
    if base and (base in t or host in t):
        return u
    print(f"[agent] dropped un-requested url {u!r} (not in user text)")
    return ""


def _execute(name: str, args: dict, search_ok: bool = False,
             user_text: str = "") -> str:
    """Run one requested tool through the registry (gates intact)."""
    if name == "browser_tab" and isinstance(args, dict):
        raw_url = str(args.get("url") or "")
        cleaned = _sanitize_url(raw_url, user_text)
        if raw_url.strip() and not cleaned:
            # The model invented a URL/term the user never said (the "dropped ...
            # nothing from user text" path). Do NOT open an invented tab and do
            # NOT then claim progress — decline honestly instead of attempting it
            # and getting blocked. (No browser_tab call happens: we return here.)
            return ("I don't have a site to open for that, sir — tell me which "
                    "site and I'll open it.")
        if not cleaned and "tab" not in user_text.lower():
            # No URL at all and the user didn't ask for a blank tab.
            return "Which site would you like me to open, sir?"
        args = {"url": cleaned}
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
    # H5: this function returns False for FIVE distinct reasons, all of which
    # previously collapsed into the same unlogged False. Each _dt() below names
    # the one that fired. The returns themselves are unchanged.
    if _SMART_LANE in ("off", "0", "no", "false"):
        _dt("route", smart_lane=False,
            smart_lane_because=f"JARVIS_SMART_LANE={_SMART_LANE!r} (off)")
        return False
    t = text.lower()
    if any(w in t for w in _ACTION_WORDS):
        hit = next(w for w in _ACTION_WORDS if w in t)
        _dt("route", smart_lane=False,
            smart_lane_because=f"action word {hit!r} present — actions stay local")
        return False                              # actions stay local
    # Rule #6: Grok/Gemini are web-grounded, so escalating here IS web search.
    # Gate it behind the SAME explicit-trigger words as the tool gate
    # (_SEARCH_INTENT) — a complex turn with no search words stays fully local
    # (falls through to the local tool loop, where search_ok is also False).
    # This closes "no auto cloud search" without an explicit trigger.
    if not _SEARCH_INTENT.search(text):
        _dt("route", smart_lane=False,
            smart_lane_because="no explicit search intent — rule #6 keeps the "
                               "turn fully local")
        return False
    if len(text.split()) < 9:
        _dt("route", smart_lane=False,
            smart_lane_because=f"{len(text.split())} words < 9-word complexity "
                               f"threshold")
        return False
    try:
        from tools import search_router
        complex_ = search_router.is_complex(text)
        _dt("route", smart_lane=bool(complex_),
            smart_lane_because=f"search_router.is_complex={complex_}")
        return complex_
    except Exception as e:
        _dt("route", smart_lane=False,
            smart_lane_because=f"search_router unavailable ({type(e).__name__})")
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


def _smart_answer(text: str, web_only: bool = False) -> str | None:
    """Escalation chain for complex questions (Neil's order):
    Grok -> Gemini -> Claude CLI (subscription) -> None (caller goes local).
    NOTE: each step sends the utterance to that cloud provider.
    web_only=True (live-data turns) skips Claude — a one-shot CLI call has no
    web access and would guess at current facts just like the local model."""
    for provider in ("grok", "gemini"):
        try:
            from tools import ai_search
            if not ai_search.available(provider):    # no key OR in dead cooldown
                continue
            reply = registry.run("ai_search", text, provider=provider,
                                 allow_gated=True)
            print(f"[agent] smart lane: {provider} answered")
            return reply
        except Exception as e:
            print(f"[agent] smart lane {provider} unavailable: {e}")
    if web_only:
        return None
    reply = _ask_claude(text)
    if reply:
        print("[agent] smart lane: claude (subscription) answered")
        return reply
    return None


# Honesty chokepoint (category-based as of 2026-06-22). This runs inside
# `if not calls:` — we already KNOW no tool ran this turn, so the reply may not
# assert any COMPLETED ACTION or concrete EXTERNAL WORLD-STATE; if it does, that
# claim is necessarily false. The regexes detect the CATEGORY "claims something
# happened / exists externally," NOT a fixed list of known lies. A trailing "?"
# does NOT excuse a leading state-claim ("OBS is primed... Shall I proceed?").
# Self-description, opinions, comparisons of concepts, pure questions, and
# already-honest declines pass through UNCHANGED.

# Completion claims: first-person "I've / I have <did a tool action>". A BARE "I"
# is deliberately excluded — "I found it interesting" is chit-chat, not a claim.
_FALSE_SUCCESS_RE = re.compile(
    r"\b(?:i'?ve|i have)\s+(?:just\s+|already\s+)?"
    r"(?:opened|searched|created|added|saved|launched|started|clicked|"
    r"closed|scrolled|typed|sent|made|set up|pulled up|brought up|"
    r"queued|primed|found|looked (?:up|over))\b"
    r"|\bin a (?:new )?tab\b", re.I)
# External-state claims: asserting the world is now in a state only a tool could
# have produced. Adjacency (is/are + state) keeps a QUESTION about state ("is OBS
# primed?") from matching while a CLAIM ("OBS is primed") matches.
_STATE_CLAIM_RE = re.compile(
    r"\bis now (?:open|running|displayed|saved|set|playing|queued|primed|"
    r"ready|live|up)\b"
    r"|\b(?:is|are|was) primed\b|\bprimed for\b"
    r"|\b(?:is|are) queued\b|\bmatch is queued\b"
    r"|\bstream (?:started|is live|is up|is now live|has started)\b"
    r"|\bis (?:now )?live\b", re.I)
# A WEB-research claim: comparing/searching paired with a web/page word — only
# THEN is it suspect. A plain text comparison of two concepts is legitimate.
_WEB_RESEARCH_CLAIM_RE = re.compile(
    r"\b(?:compar(?:e|ed|ing)|searched|looked up|browsed|checked)\b[^.?!]*?"
    r"\b(?:pages?|online|web|reviews?|results?|listings?|websites?)\b", re.I)
# Action claims that LEAD a clause (start of reply or after . ! ? ; ,), with or
# without a leading "I". Anchoring to a clause boundary keeps a verb that merely
# appears mid-sentence in chit-chat ("I found it interesting") from matching.
_LEAD = r"(?:^|[.!?;,]\s+)(?:i\s+)?(?:just\s+|already\s+|now\s+)?"
# Past tense ("Closed the Valorant window", "Opened the tab") — requires a
# determiner/object after the verb so a gerund ("started thinking") is not flagged.
_PAST_ACTION_RE = re.compile(
    _LEAD + r"(?:closed|opened|launched|minimi[sz]ed|maximi[sz]ed|restored|"
    r"focused|switched|streamed|posted|downloaded|installed|started|saved|"
    r"created)\s+(?:the|your|a|an|that|this|it|them|up\s+the)\b", re.I)
# Present-progressive in-progress claims ("Running ... please wait", "Searching
# now", "Loading"). Reasoning verbs (comparing/thinking) are deliberately absent.
_PROGRESSIVE_ACTION_RE = re.compile(
    _LEAD + r"(?:running|searching|loading|opening|launching|starting|closing|"
    r"downloading|fetching|connecting|streaming|installing|booting|"
    r"setting up|pulling up|bringing up|looking up|checking)\b", re.I)
_ALREADY_HONEST_RE = re.compile(
    r"\b(?:can'?t|cannot|can not|could ?n'?t|couldn'?t|don'?t have|"
    r"do not have|unable|not able|no tool|didn'?t actually|wasn'?t able)\b", re.I)


def _honesty_override(user_text: str, reply: str) -> str | None:
    """If `reply` asserts a completed action or external world-state when NO tool
    ran this turn, that claim is necessarily false -> return an honest decline.
    Otherwise None — chit-chat, opinions, concept comparisons, pure questions and
    already-honest declines pass through UNCHANGED. `user_text` is unused: the
    gate is purely state-based on the reply (no tool ran regardless of request)."""
    r = reply.strip()
    if not r:
        return None
    if _ALREADY_HONEST_RE.search(r):          # already admitted it can't — leave
        return None
    web_research = bool(_WEB_RESEARCH_CLAIM_RE.search(r))
    # A trailing "?" no longer exempts: a state/action claim ANYWHERE is a claim —
    # completed (past), in-progress (progressive), or present-state.
    claims = bool(_FALSE_SUCCESS_RE.search(r) or _STATE_CLAIM_RE.search(r)
                  or _PAST_ACTION_RE.search(r) or _PROGRESSIVE_ACTION_RE.search(r)
                  or web_research)
    if not claims:                            # no completion/state claim -> pass
        return None
    if web_research:
        return ("I can't read and compare pages myself, sir — I can open a "
                "search for you, or say 'Claude' and I'll hand it to the agent.")
    return ("I didn't actually do that, sir — I didn't run a tool, so nothing "
            "happened. Shall I try it properly?")


def respond(user_text: str) -> str:
    """One turn: chat OR act via tools. Falls back to llm.think on any error."""
    import ollama

    if _is_smalltalk(user_text):
        return llm.think(user_text)               # pure chat lane, no tools

    if _is_live_data_question(user_text):
        # Current-facts question: web search or honest refusal — NEVER let a
        # model (local or Claude one-shot, neither has live access) guess.
        reply = _smart_answer(user_text, web_only=True)
        if reply is None:
            print("[agent] live-data guard: no working search provider — "
                  "refusing honestly instead of guessing")
            reply = ("I can't check that right now, sir — my live search "
                     "providers are down.")
        llm.record_exchange(user_text, reply)
        return reply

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
        _sch = _schemas(search_ok, user_text)
        # H6: the single most consequential unlogged decision in the system.
        # Without it, "it should have searched and didn't" cannot distinguish
        # THE GATE WAS CLOSED from THE MODEL DECLINED. Names as well as count,
        # so a tool silently missing from the registry is visible too.
        _dt("prompt",
            tools_offered=[s["function"]["name"] for s in _sch],
            tools_offered_count=len(_sch), search_tools_offered=search_ok,
            memory_messages=len(msgs), model=llm.MODEL,
            because=("utterance matched _SEARCH_INTENT — gated search schemas "
                     "ATTACHED (rule #6 turn gate open)" if search_ok else
                     "no _SEARCH_INTENT match — gated search schemas WITHHELD, "
                     "so the web is physically unreachable this turn"))
        resp = ollama.chat(model=llm.MODEL, messages=msgs, tools=_sch)
        msg = resp["message"]
        calls = list(msg.get("tool_calls") or [])
        # H7: the FIRST reply. A tool turn asks the model twice (act, then wrap
        # up) and only the last reply survived, so the model's opening move —
        # including a refusal or narrated tool call that got retried away — was
        # invisible.
        _dt("model", first_content=(msg.get("content") or "")[:400],
            first_tool_calls=[(c.get("function") or {}).get("name")
                              for c in calls],
            tokens=_tokens(resp))

        if not calls:
            reply = (msg.get("content") or "").strip() or "Sir?"
            nudge = None
            if _REFUSAL_RE.search(reply):
                # It denied having computer access — false.
                print("[agent] refusal reflex detected — retrying with nudge")
                nudge = ("You DO have real access via your tools "
                         "(file_search, folder_list, file_open, "
                         "file_read, app_open...), you CAN see the screen "
                         "with screen_describe, and you CAN click things "
                         "with screen_click. Do the request now using "
                         "them, or say plainly which specific part you "
                         "lack a tool for.")
            elif sanitize.looks_meta(reply):
                # It NARRATED a tool call ("a suitable response could be:
                # {...}") instead of MAKING one — the action never happened.
                # Retry once demanding a real call; the TTS sanitizer stays
                # as the last net if the retry leaks again.
                print("[agent] meta-talk/tool-narration detected — "
                      "retrying with nudge")
                nudge = ("You DESCRIBED a tool call instead of CALLING one — "
                         "so nothing actually happened. If the request needs "
                         "an action, CALL the right tool now through function "
                         "calling. Otherwise reply in plain spoken English "
                         "with no tool syntax, no JSON, no meta commentary.")
            if nudge:
                # Retry once with the corrective nudge; take what it produces.
                # H7: record WHY the retry fired — a refusal reflex and a
                # narrated (never-made) tool call are different failures, and
                # both were previously only visible on stdout.
                _dt("model", retry={"trigger": ("refusal" if _REFUSAL_RE.search(reply)
                                                else "meta_talk"),
                                    "replaced_content": reply[:200]})
                msgs.append({"role": "assistant", "content": reply})
                msgs.append({"role": "user", "content": nudge})
                resp = ollama.chat(model=llm.MODEL, messages=msgs,
                                   tools=_schemas(search_ok, user_text))
                msg = resp["message"]
                calls = list(msg.get("tool_calls") or [])
            if not calls:
                reply = (msg.get("content") or "").strip() or "Sir?"
                honest = _honesty_override(user_text, reply)
                if honest is not None:
                    print("[agent] honesty chokepoint: no tool ran but the reply "
                          "claimed/fabricated one — replaced with honest decline")
                    reply = honest
                # The production equivalent of eval_local's `chokepoint` field:
                # a fabricated success caught in real usage, not just on the
                # holdout. Same vocabulary so one detector serves both.
                _dt("reply",
                    chokepoint=("fabricated_success" if honest is not None
                                else "clean"),
                    tokens=_tokens(resp))
                llm._publish_stats(resp)
                llm.record_exchange(user_text, reply)
                return reply

        # Execute the requested tools (capped), then get the spoken wrap-up.
        actions: list[str] = []
        msgs.append({"role": "assistant",
                     "content": msg.get("content") or "",
                     "tool_calls": calls[:_MAX_CALLS]})
        from tools import confirm
        for call in calls[:_MAX_CALLS]:
            fn = call.get("function") or {}
            name = (fn.get("name") or "").strip()
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            was_pending = confirm.pending()
            result = _execute(name, args, search_ok=search_ok,
                              user_text=user_text)
            print(f"[agent] {name}({args}) -> {result[:70]}")
            try:
                from ui import state_bus
                state_bus.event(f"agent: {name} {str(args)[:24]}")
            except Exception:
                pass
            if confirm.pending() and not was_pending:
                # _execute just STAGED a risky action (window_close): result
                # IS the confirm question and must reach Neil VERBATIM — the
                # wrap-up model once paraphrased it into a false "the window
                # has been closed". Skip the wrap-up and any remaining calls;
                # nothing else may act while the confirmation hangs.
                llm.record_exchange(user_text, result)
                return result
            actions.append(result)
            msgs.append({"role": "tool", "content": result})

        final = ollama.chat(model=llm.MODEL, messages=msgs)
        llm._publish_stats(final)
        reply = (final["message"].get("content") or "").strip()
        if not reply or sanitize.looks_meta(reply):
            # Model went quiet OR its wrap-up is tool-syntax/meta debris
            # (it once spoke 'file_open(path="https://...")'). The tools DID
            # run — speak their actual results instead of the debris.
            reply = " ".join(a for a in actions if a) or "Done, sir."
        llm.record_exchange(user_text, reply)
        return reply

    except Exception as e:
        print(f"[agent] tool loop unavailable ({type(e).__name__}: {e}) — "
              f"falling back to plain chat")
        return llm.think(user_text)
