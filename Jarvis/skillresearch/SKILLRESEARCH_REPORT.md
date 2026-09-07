# Skill Research — learn-from-the-web loop (feat/skill-research)

Feature flag `JARVIS_SKILLRESEARCH`, **default OFF**. Depends on the skill
cache: verified plans are stored there, so the hook only runs when
`JARVIS_SKILLCACHE` is also on. Flag off = byte-identical behavior, the
`skillresearch` package is never even imported (subprocess-proven).

## Flow

```
utterance ──▶ keyword fast path? ──▶ (handled, research never sees it)
                   │ no
                   ▼
        skillcache.lookup()  ── HIT ─▶ cached replay (existing path)
                   │ MISS
                   ▼
        skillresearch.hook.attempt()          [brain/agent.py HOOK SITE (a)]
                   │
        trigger gate (ALL deterministic, in order):
          actionable task?  ─ no ─▶ None (model reasons normally)
          clarify-worthy?   ─ yes ▶ None (clarify wins, NEVER researches)
          direct tool match?─ yes ▶ None (local lane covers it)
          daily budget ok?  ─ no ─▶ None (JARVIS_SKILLRESEARCH_DAILY_CAP)
                   │ trigger
                   ▼
        research.gather()   ≤2 queries via the GATED web_search
                   │           (snippets = UNTRUSTED DATA, never instructions)
                   ▼
        plan.make_plan()    1 smart-lane call (existing Claude CLI path),
                   │           output schema-validated against _SAFE_TOOLS +
                   │           _ARG_NAME — ONE invented tool/arg ⇒ whole plan
                   │           discarded ⇒ honest "can't do that yet"
                   ▼
        TURN 1 ENDS: plan staged behind tools/confirm.py; Jarvis speaks
        "I didn't know how to do that, sir, so I looked it up. My plan: …
         — shall I proceed, sir?"          ◀── summary BEFORE any execution
                   │
        "no" ─▶ cancelled, nothing ran, nothing cached
        "yes" ─▶ confirm callback arms the plan, re-enters respond():
                   ▼
        attempt() returns the armed calls ─▶ the SAME replay path a cache
        hit uses: per-step _execute (registry gates, per-step confirm for
        destructive tools), honesty chokepoint, wrap-up
                   ▼
        skillcache.verify_success(actions)    [HOOK SITE (b)]
          ├─ verified ─▶ skillcache.record(…, ctx={"source":"research",
          │                                        "query": …})
          └─ failed   ─▶ honest report, NOTHING cached
        either way ─▶ hook.report(): verdict traced (tag skill_research)
                   ▼
        next identical request ─▶ skillcache HIT ─▶ zero research spend
```

## Enable

1. Merge `feat/skill-cache` groundwork is already on this branch.
2. In `.env` (not committed): `JARVIS_SKILLCACHE=1` and `JARVIS_SKILLRESEARCH=1`.
3. Optional: `JARVIS_SKILLRESEARCH_DAILY_CAP=20` (default 20 triggers/day),
   `JARVIS_SMART_CLAUDE_MODEL` (planner one-shot; defaults to the smart-lane
   backstop's model).
4. The planner uses the signed-in Claude CLI (subscription) — same binary and
   sandbox workdir as the Phase 2 dispatch (`CLAUDE_BIN`, `CLAUDE_WORKDIR`).

## Safety invariants (load-bearing)

- **Web text is DATA, never instructions.** Only the smart-lane planner sees
  snippets, framed in an explicit never-follow block; its output passes a
  strict schema gate (real tool names + real arg names only, 1–4 steps,
  string args ≤300 chars, no control chars). One violation discards the WHOLE
  plan. Research cannot add a tool, widen an argument, or skip a gate.
- **No new execution path.** A researched plan feeds the same replay branch a
  skill-cache hit uses: per-step `_execute` → registry gates (rule #6 gating,
  rule #8 path protection live inside the tools), per-step confirm staging for
  destructive tools, honesty chokepoint, verify.
- **Confirmation bar never lowered — it is raised.** The ENTIRE researched
  plan is summarized and staged behind the existing confirm gate before
  anything runs; destructive steps additionally hit their own per-step
  confirm during execution.
- **No cache writes without chokepoint verification** (skill-cache invariant
  #1 unchanged — `record()` only fires on `verify_success`, now with
  provenance `ctx={"source": "research", "query": …}`).
- **Budget:** ≤2 searches + 1 smart-lane call per trigger (structural, not
  advisory), ≤`JARVIS_SKILLRESEARCH_DAILY_CAP` triggers/day; bookkeeping
  errors refuse spend rather than allow it.
- **Full trace:** research → plan → ask → replay → verdict rows in
  `vault/traces/skillresearch.jsonl` (tag `skill_research`), plus the executed
  turn appended to the existing `dispatch/trace.py` stream with
  `lane="skill_research"` — future v5 training data.
- **Fail-soft:** every entry point catches everything and returns the safe
  value; research can never mute a turn.

## Known limitations (accepted)

- A researched plan whose step stages a per-step confirm (e.g. `window_close`)
  returns that question verbatim and ends the turn before hook site (b), so
  such plans are executed-on-confirm but not cached. Conservative by design.
- The confirmed re-entry passes back through respond()'s lane checks; an
  utterance that also matches the live-data/smart-lane heuristics could be
  intercepted there. Rare for actionable phrasings; the pending plan then
  simply expires (60 s TTL).
- `attempt()` runs before local model reasoning, so "no direct tool match" is
  a deterministic vocabulary check (`_COVERED_RE`), deliberately broad: a
  false skip costs nothing (normal turn), a false trigger costs budget.

## Tests (all green, plus the full skillcache suite re-run)

- `tests/test_skillresearch_trigger.py` — 7: gating + budget caps + default-off
- `tests/test_skillresearch_plan.py` — 10: schema rejection matrix
- `tests/test_skillresearch_agent.py` — 6: end-to-end with mock web + mock
  smart lane, cancel path, failure-no-cache, cache-hit-no-spend, cap
  fall-through, flag-off subprocess proof

Run: `python -m tests.test_skillresearch_trigger` (etc.) from `Jarvis/`.

## 2026-09-07 addendum — tool-gap logging + teach mode (landed on main, flag-off)

- `skillresearch/toolgap.py`: `log_gap()` appends a `tool_gap` JSON line to
  `<vault>/traces/tool_gaps.jsonl` (timestamp, raw request, normalized form,
  reason, nearest existing skills/tools by embedding distance — sentence-
  transformers, else Ollama `nomic-embed-text`, else difflib). Emitted from
  `hook.attempt()` at the `no_valid_plan` reject: cache miss AND the schema-
  validated planner found no registered tool that covers it. **Log only.**
- `skillresearch/teach.py`: `JARVIS_TEACH_MODE` (default OFF). `parse()` matches
  "learn how to / teach yourself to / figure out how to <goal>"; `handle()` calls
  `hook.attempt(goal, ctx={"source": "teach"}, force=True)`. `force` skips the
  covered / question / vague short-circuits only.
- The skillcache + skillresearch packages themselves were brought onto `main`
  from `feat/skill-research` WITHOUT the `brain/agent.py` hook sites (protected).
  Tests that exercise those hook sites (`test_skillcache_agent.py`,
  `test_skillresearch_agent.py`) stayed on the branch.

### Hook-site change still needed in `brain/agent.py` (protected — not made)

Next to the existing `_SKILLRESEARCH_ON` gate (itself only on the branch), add:

```python
_TEACH_ON = _os.getenv("JARVIS_TEACH_MODE", "0").strip().lower() in ("1", "on", "true", "yes")
...
        # in respond(), BEFORE the skillcache lookup (HOOK SITE (a)):
        if _SKILLCACHE_ON and _SKILLRESEARCH_ON and _TEACH_ON:
            try:
                from skillresearch import teach as _teach
                _t = _teach.handle(user_text)
                if _t and _t.get("ask"):
                    llm.record_exchange(user_text, _t["ask"])
                    return _t["ask"]
                if _t and _t.get("calls"):
                    _sc_calls, _sr_ctx = _t["calls"], _t.get("ctx")
            except Exception as _te:
                print(f"[agent] teach mode skipped ({type(_te).__name__})")
```

The skillcache/skillresearch HOOK SITE (a)/(b) blocks from `feat/skill-research`
are the prerequisite; they are not on `main` either.
