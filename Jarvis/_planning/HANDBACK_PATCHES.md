# Hand-back patches — protected `brain/agent.py` (apply by hand)

These fix two bugs the codebase sweep found in `brain/agent.py` (PROTECTED — not
edited by Claude Code per Neil's call). Apply each by hand. Line numbers are as
of commit `3081739`; match on the BEFORE text if they've drifted.

---

## Patch 1 — `_ask_claude` bypasses the daily budget cap (cost leak) — REQUIRED

**Why:** `_ask_claude` (the smart-lane backstop) shells out to the real `claude`
CLI on every complex question Grok/Gemini can't answer, but never checks
`budget.can_dispatch()` before spending or `budget.record()` after. CLAUDE.md's
"budget cap so a runaway job can't rack up cost" does NOT currently cover this
lane — a stuck/over-triggering smart lane spends subscription/API cost invisibly
and never shows in `spent_today()`.

**Location:** `brain/agent.py`, function `_ask_claude` (~line 302).

**BEFORE:**
```python
    import subprocess
    from agents import config as acfg
    from security.paths import assert_safe_workdir, check_command_safety
    model = _os.getenv("JARVIS_SMART_CLAUDE_MODEL", "claude-sonnet-4-6")
```
**AFTER:**
```python
    import subprocess
    from agents import config as acfg, budget
    from security.paths import assert_safe_workdir, check_command_safety
    if not budget.can_dispatch():          # respect the same daily cap as dispatch
        print("[agent] claude backstop skipped — daily budget exhausted")
        return None
    model = _os.getenv("JARVIS_SMART_CLAUDE_MODEL", "claude-sonnet-4-6")
```

**AND** record the cost after a successful call.

**BEFORE:**
```python
        if data.get("is_error"):
            return None
        out = (data.get("result") or "").strip()
        return out[:600] or None
```
**AFTER:**
```python
        if data.get("is_error"):
            return None
        budget.record(float(data.get("total_cost_usd") or 0.0))   # count the spend
        out = (data.get("result") or "").strip()
        return out[:600] or None
```

---

## Patch 2 — internal control strings can reach TTS — REQUIRED (polish/honesty)

**Why:** When `browser_tab` is called with no/blocked URL, `_execute` returns
parenthetical CONTROL notes meant for the wrap-up model, e.g.
`"(no site given — ask the user which site or video)"` (line ~228) and
`"(blocked: that link wasn't something the user asked for …)"` (line ~223). Those
get appended to `actions`. If the wrap-up model goes quiet/meta, the fallback at
~line 523 speaks `actions` verbatim — so Neil hears the internal note.

**Location:** `brain/agent.py`, in `respond()` (~line 523), the spoken fallback.

**BEFORE:**
```python
            reply = " ".join(a for a in actions if a) or "Done, sir."
```
**AFTER:**
```python
            # Drop internal control notes (parenthetical, e.g. "(no site given…)")
            # so they never reach TTS; speak only real tool outcomes.
            spoken = [a for a in actions if a and not a.lstrip().startswith("(")]
            reply = " ".join(spoken) or "I need a bit more to go on there, sir."
```

---

## Patch 3 — proactive "hand this to Claude?" on an honest decline — OPTIONAL

**Why:** The confirm-gated hand-off already works for EXPLICIT requests
("use/ask/send … to Claude", built in `voice/loop.py`, commit `3081739`). This
optional patch makes Jarvis VOLUNTEER the hand-off when its honesty chokepoint
declines a research task it can't do — i.e. "I can't do that myself, sir. Shall I
hand it to Claude?" → yes dispatches. Needs a tiny signal from `brain/agent.py`
that `voice/loop.py` reads (the loop side degrades gracefully via `getattr`, so
it's a no-op until this patch is applied).

**Location:** `brain/agent.py`. Add a module-level slot near the honesty helpers:
```python
# Set by _honesty_override when it declines a research task; voice/loop.py reads
# and clears it to offer a confirm-gated Claude hand-off. Single-threaded turn.
_PENDING_HANDOFF: str | None = None


def take_pending_handoff() -> str | None:
    """Pop the task awaiting a Claude hand-off offer, if any."""
    global _PENDING_HANDOFF
    t, _PENDING_HANDOFF = _PENDING_HANDOFF, None
    return t
```

In `_honesty_override`, the research branch — set the slot before returning:
**BEFORE:**
```python
    if research:
        return ("I can't read and compare pages myself, sir — I can open a "
                "search for you, or say 'Claude' and I'll hand it to the agent.")
```
**AFTER:**
```python
    if research:
        global _PENDING_HANDOFF
        _PENDING_HANDOFF = user_text
        return ("I can't read and compare pages myself, sir. Shall I hand this "
                "to Claude?")
```

Then in `voice/loop.py`, right after `reply = bridge.handle(user_text, agent.respond)`
in the brain-lane branch, add (non-protected — I can apply this side once you've
done the agent.py half, or you can):
```python
        _ho = getattr(agent, "take_pending_handoff", lambda: None)()
        if _ho:
            from tools import confirm
            confirm.stage(f"sending “{_ho[:50]}” to Claude",
                          lambda t=_ho: agent_dispatch.dispatch(t, on_done))
```
The reply already ends with "Shall I hand this to Claude?", so a following "yes"
resolves the staged dispatch.

---

### After applying
Run the offline checks: `.venv\Scripts\python.exe -m tests.test_agent_honesty`
and a quick smoke of a complex question with both AI providers off to confirm the
budget skip path. Nothing else in the stack depends on these.
