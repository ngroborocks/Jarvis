# SKILLCACHE_REPORT — self-learning command cache

**Branch:** `feat/skill-cache` · **Flag:** `JARVIS_SKILLCACHE` (default **OFF**)
**Scope:** new module `skillcache/` + two gated hook sites in `brain/agent.py` +
`.env.example` + tests. No changes to `killswitch.py`, `supervisor.py`, `llm.py`,
or anything else in `brain/`.

## What it does

Verified past commands are stored as (normalized utterance → embedding → the
exact executed plan). When a similar command recurs, its known-good plan is
retrieved, its **arguments** are adapted to the new phrasing by a small local
model, and it is re-run **through the normal dispatcher + honesty chokepoint** —
replacing re-reasoning with replay. The cache only ever *proposes*.

## Module layout (`skillcache/`)

| File | Role |
|---|---|
| `store.py` | SQLite persistence (`vault/skillcache.db`) |
| `embed.py` | sentence-transformers embedder, `cuda:1` (4070 Ti) / CPU fallback, in-db cache |
| `match.py` | normalize + cosine over non-quarantined rows, band decision |
| `adapt.py` | constrained arg adaptation via Ollama `qwen3:8b`, hard-validated |
| `hook.py` | public API: `lookup` / `record` / `report_result` (+ `verify_success`) |
| `log.py` | cache-event telemetry → `vault/traces/skillcache.jsonl` |
| `config.py` | env flags (`JARVIS_SKILLCACHE`, `JARVIS_SKILLCACHE_ADAPT_MODEL`) |

## Schema (`skills` table)

```
id INTEGER PK | utterance_norm TEXT | embedding BLOB | plan_json TEXT |
context TEXT | hits INTEGER | success_streak INTEGER | quarantined INTEGER |
created REAL | last_used REAL
```

`plan_json` is the exact executed plan `[{"name","args"}, ...]`. `success_streak`
is a **signed run**: positive = consecutive successes, negative = consecutive
failures (a success resets a failure run and vice-versa). Reaching **−2** (two
consecutive failed replays) sets `quarantined=1` — a soft delete: the row is kept
for forensics but excluded from matching.

## Thresholds (`match.py`)

| cosine | decision | action |
|---|---|---|
| ≥ 0.92 | **HIT** | adapt args + replay the cached plan |
| 0.80 – 0.92 | **ASK** | log `cache_ask`; single-shot `respond()` falls through (the "same steps?" confirm belongs to the voice loop) |
| < 0.80 | **MISS** | normal reasoning path |

## Honesty invariants (how each is enforced)

1. **Record only real successes.** `hook.record()` is a hard no-op unless
   `verified=True`, and `agent.py` only calls it when `verify_success(actions)` is
   true — a conservative gate that rejects any `(failed…)`, decline, or
   unconfirmed result, and requires ≥1 executed action. When unsure it does **not**
   cache.
2. **Never bypass execution.** `lookup()` returns tool calls; `agent.py` runs them
   through the same `_execute` path (registry + gates + confirm-gate) that
   model-produced calls use. The cache proposes; the dispatcher executes and
   verifies.
3. **Quarantine on failure.** `report_result(ok=False)` decrements the streak;
   `store.report` quarantines at the 2nd consecutive failure.
4. **Telemetry.** Every lookup/record/result emits a `cache_hit | cache_miss |
   cache_ask | cache_record | cache_result` event with `entry_id`, `score`, and
   `latency_ms`. (See "trace note" below.)

## The two hook sites (verbatim, `brain/agent.py`)

Both are guarded by `_SKILLCACHE_ON` (`os.getenv("JARVIS_SKILLCACHE","0") in
{1,on,true,yes}`); the `skillcache` import lives **inside** the guard, so with the
flag off nothing is imported.

**Site (a) — pre-dispatch**, top of the `try` in `respond()`:
```python
        # HOOK SITE (a): propose a verified plan for a repeated command instead
        # of re-reasoning. PROPOSE-only — the plan still runs through the same
        # _execute + honesty path below; nothing is recorded unless it verifies.
        _sc_entry = None
        _sc_calls = None
        if _SKILLCACHE_ON:
            try:
                from skillcache import hook as _skillcache
                _hit = _skillcache.lookup(user_text)
                if _hit:
                    _sc_entry, _sc_calls = _hit["entry_id"], _hit["calls"]
            except Exception as _sce:
                print(f"[agent] skillcache lookup skipped ({type(_sce).__name__})")
        if _sc_calls is not None:
            calls = _sc_calls               # replay: skip model re-reasoning
            msg = {"content": ""}
        else:
            resp = ollama.chat(model=llm.MODEL, messages=msgs,
                               tools=_schemas(search_ok))
            msg = resp["message"]
            calls = list(msg.get("tool_calls") or [])
```

**Site (b) — post-verification**, just before `llm.record_exchange`:
```python
        # HOOK SITE (b): post-verification. Only chokepoint-verified real
        # successes touch the cache. Replays feed their outcome back (streak /
        # quarantine); fresh successes are recorded for future replay.
        if _SKILLCACHE_ON:
            try:
                from skillcache import hook as _skillcache
                _sc_ok = _skillcache.verify_success(actions)
                if _sc_entry is not None:
                    _skillcache.report_result(_sc_entry, _sc_ok)
                elif _sc_ok:
                    _skillcache.record(user_text, calls, verified=True)
            except Exception as _sce:
                print(f"[agent] skillcache record skipped ({type(_sce).__name__})")
```

(Plus one constant, `_SKILLCACHE_ON`, beside the existing `_SMART_LANE` flag.)

## Test results — 26/26 green

Run with the app venv (`Jarvis/.venv`), from `Jarvis/`:
`python -m tests.test_skillcache_<name>`

| Suite | Result | Covers |
|---|---|---|
| `test_skillcache_store` | 5/5 | insert, hit-bump, **quarantine after 2 consecutive failures**, success resets failure run |
| `test_skillcache_match` | 6/6 | normalize + HIT/ASK/MISS bands, quarantined excluded, unavailable-embedder → MISS |
| `test_skillcache_adapt` | 7/7 | valid adaptation passes; **rejected on tool-name / count drift**, unregistered tool, malformed output, model error |
| `test_skillcache_integration` | 4/4 | miss→record→hit replays via fake dispatcher→report; never records a non-success; 2 fails → quarantine → stops matching |
| `test_skillcache_agent` | 4/4 | agent wiring: **miss → reason then record**; **hit → NO re-reasoning, replay via `_execute`, report_result**; failed replay → `report_result(False)`; **flag-off subprocess: `skillcache` never imported** |

## How to enable

1. `pip install -r skillcache/requirements.txt` (adds `sentence-transformers`;
   torch is already in the venv). Not installed by default — with the flag off the
   embedder is never touched.
2. Set `JARVIS_SKILLCACHE=1` in `.env` (optionally
   `JARVIS_SKILLCACHE_ADAPT_MODEL=qwen3:8b`, the default).
3. Ensure Ollama has the adaptation model: `ollama pull qwen3:8b`.

With the flag off, behavior is identical to today and no `skillcache` code is
imported (proven by `test_flag_off_no_skillcache_import`).

## Trace note (an honest caveat on invariant #4)

The dispatch's authorized-edit scope keeps all new code under `skillcache/` +
`tests/` (no edit to `dispatch/trace.py`). So cache events are written to their
own JSONL stream, `vault/traces/skillcache.jsonl`, **joinable to the main turn
trace by `ts` + utterance**, rather than as extra fields on the main turn record.
Folding `cache_hit/entry_id/latency_ms` directly into `dispatch/trace.make_record`
is a deferred ~2-line change if a single unified record is preferred later.

## What feeds v5 training

`vault/skillcache.db` and `vault/traces/skillcache.jsonl` together become a
supervised signal for the next brain:
- **Positive pairs:** `(utterance_norm → plan_json)` rows with a high
  `success_streak` are confirmed *command → correct-tool-plan* examples — exactly
  the tool-calling behavior v4 is weakest at, now grounded in real verified
  executions rather than teacher-model guesses.
- **Hard negatives:** `quarantined=1` rows are plans that *looked* right by
  similarity but failed on replay — high-value negatives for teaching the model
  where surface similarity misleads.
- **Adaptation supervision:** `cache_hit` events pair a cached plan + a new
  utterance + the adapted args that verified — training data for the arg-slot
  reasoning the constrained adapter does today.
- **Retrieval calibration:** logged `score` vs. eventual `outcome` tunes the
  0.92 / 0.80 thresholds empirically for v5.

All of this is real-execution ground truth, gated by the honesty chokepoint —
never fabricated successes.
