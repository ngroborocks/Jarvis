# TRACE_COVERAGE — what a turn logs today, and what a decision trace needs

**Date:** 2026-08-09 · **Branch:** `audit/scope-v6` · **Mode:** READ-ONLY.

---

> ## PHASE 0 IS BUILT — 2026-08-10
>
> Shipped on **`fix/v5-resume-wiring`** (`596838b`, `6c0ba34`, `c208184`,
> `2b47e07`, `3d09466`), not on this branch. §0-§3 below are kept as the gap
> analysis that justified the work; several of their claims are now **out of date
> because they were fixed**, not merely noted:
>
> - "`route_reason` is a lie by construction" — it now carries the matcher that
>   fired plus the ones that also fired (`voice/loop.py:_record_route`).
> - "no turn id" — `turn_id` joins all four sinks (`dispatch_log.SCHEMA` gained
>   it as an **appended** field, so positional readers are unaffected).
> - "no latency anywhere" — every stage and every tool call is timed.
> - "post-STT normalization: the stage does not exist" — `voice/normalize.py` is
>   a real, logged stage. It is still an **identity transform**; what it adds is
>   visibility, including that the four wake-strippers disagree.
> - "`tools_offered` is unlogged" — names **and** count, per turn.
>
> ### Deviations from the spec in §3-§5, and why
>
> | Spec said | As built | Why |
> |---|---|---|
> | ISO `…T14:03:22.481Z-a3f1` | `20260810T053224295Z-a3f1` | the id names the payload sidecar **directory**, and `:` is illegal in a Windows path |
> | H14 in `brain/llm.py:_publish_stats` | `brain/agent.py:_tokens` | `llm.py` is in the operator's hard-stop list. **Consequence: the pure-chat lane (`llm.think`) reports no tokens** — a real gap, deferred |
> | H10 returns a structured verify | H10 **observes only** | giving `_verify_click` a `{match}` return is Phase 4.1's job. Phase 0 records `match: null` where the answer is genuinely unknown rather than poaching that phase |
> | `route.considered` "optional, expensive" | **included** | the matchers are evaluated eagerly into named locals before the dispatch chain runs, so it cost a `locals()` snapshot — not the 30-branch refactor budgeted in §5 |
> | — | `config.warnings[]` | two config debts from `SCOPE_AUDIT.md` §6.2 surfaced as per-turn observations instead of edits (`.env` is never written) |
>
> ### Also corrected since the audit
>
> `SCOPE_AUDIT.md` §6.2 lists a duplicated `OLLAMA_MODEL` in `.env`. **That was
> fixed independently on 2026-08-10** — the earlier line is now commented out.
> The detector added in Phase 0 correctly reports no duplicates; it is kept
> because the hazard recurs silently.
>
> Not in Phase 0, by instruction: `screen_type` / `screen_press` /
> `screen_scroll` remain absent from `_SAFE_TOOLS`. They enter with their
> confirm gates and verify-after-step in the later phase, per V6_PLAN.
>
> Read a trace with: `python training/trace_review.py --last 10`

---

The question this answers: *for one spoken turn, can we reconstruct every
decision Jarvis made and why?* Today the answer is no. We can reconstruct **what
happened** — we cannot reconstruct **why**, and we cannot see **where the time
went**.

This is the instrument that debugs every other v6 build, so it is Phase 0 in
V6_PLAN.md.

---

## 0. The three logs that exist today

| Sink | Writer | Shape | Committed? |
|---|---|---|---|
| `vault/traces/smartlane.jsonl` | `dispatch/trace.py:96` `append_turn` | **one row per turn**, all lanes | gitignored (`Jarvis/.gitignore`) |
| `vault/traces/planner.jsonl` | `dispatch/trace.py:127` `append_planner_step` | one row per planner **subgoal step** | gitignored |
| `vault/dispatch_log/YYYY-MM.jsonl` | `dispatch/log.py:119` `dispatch_log_append` | one row per **routing decision** (agent lane only), + `corrections.jsonl` | gitignored |

Plus three non-JSONL surfaces:

- `journal.md` — prose `- **You:** … - **Jarvis:** …` pairs (`brain/llm.py:95`).
- `memory/thoughts/` — `thoughts.log_turn(user_text, reply, lane)`
  (`voice/loop.py:1253`).
- `ui/state_bus.event(...)` — ~20 call sites, a one-line human ticker for the
  HUD. **Not persisted**, no timestamps, no correlation id.
- `stdout` — `print(f"[turn] lane={lane} heard=...")` (`loop.py:1244`),
  `[stt] model=… device=…` at boot, `[agent] dropped un-requested url …`,
  `[planner] {goal!r} -> [{names}]`. These carry the richest *reasons* in the
  whole system and **none of them are captured anywhere**.

### The per-turn record, exactly as written

`dispatch/trace.py:81` `make_record`:

```json
{
  "ts":            "<iso8601 utc>",
  "heard":         "<final transcript>",
  "lane":          "agent|chat|rag|desktop|screen|files|…|other|error",
  "route_reason":  "<same string as lane>",
  "model":         "<dispatch.model_config.MODEL_ID>",
  "tool_calls":    [{"name":…, "args":…, "real_result":…}],
  "spoken_reply":  "<final reply>",
  "outcome":       "success|partial|fail"
}
```

Two structural properties worth keeping:

- **`outcome` is derived from real tool `ok` flags, never from reply wording**
  (`trace.py:67` `outcome_of`). That is the right invariant.
- Tool calls are captured by a `contextvars`-scoped buffer in the registry
  itself (`tools/registry.py:35`, `start_trace`/`stop_trace`), so **every**
  `registry.run` in the turn is recorded including calls made inside the brain
  lane. Background threads default to `None` and cannot pollute the buffer.
- The writer is a daemon-thread queue (maxsize 2000), fail-soft and
  non-blocking, and drops loudly (`[trace] WARNING: trace queue full`).

And the two structural defects:

- **`route_reason` is a lie by construction.** `voice/loop.py:775` passes
  `route_reason=lane` — the field name promises a reason and receives the label.
  There has never been a reason in the trace.
- **`lane` is reverse-engineered after the fact.** `loop.py:1219-1240` computes
  it from a 17-branch `if/elif` over whichever intent variables happen to be
  non-`None` at the end of the turn, inside a `try/except` that falls back to
  `"error"`. The label is a *reconstruction*, not a record of the decision.

### `tool_calls[].args` is lossy

`registry._trace_args` (`registry.py:52`) stringifies every arg with `str(a)[:200]`
and `real_result` with `str(result)[:600]`. For text tools that is fine. For
`screen_locate` it is fatal: the tool returns a JSON payload of every element
with bboxes, and 600 characters truncates it after roughly four elements. **You
cannot audit a grounding decision from the current trace** — and the v5 grader's
central check (does `screen_click.element_id` exist in the preceding
`screen_locate` result?) is unrunnable against production traces for exactly
this reason.

---

## 1. Stage-by-stage coverage

`✓` logged · `~` partial or unpersisted · `✗` absent.
"Because" = is the *reason* for the decision recorded anywhere?

### Stage 1 — STT raw

| | |
|---|---|
| **Logged** | `~` The *final* transcript lands in `trace.heard` and `journal.md`. |
| **Where** | `smartlane.jsonl.heard` |
| **Missing** | The raw string is never distinguished from the post-processed one (there is no post-processing — see stage 2). No confidence/avg-logprob, no audio duration, no wake-word score, no whisper model id **per turn** (the model is printed once at boot, `voice/stt.py:81`, and never correlated to a turn). `JARVIS_STT_MODEL` and the fallback-ladder outcome are invisible — if `large-v3-turbo` silently fell back to `small.en` at boot, no trace row shows it. |
| **Because** | `✗` |

### Stage 2 — Post-STT normalization

| | |
|---|---|
| **Logged** | `✗` — **the stage does not exist.** |
| **Where** | nowhere |
| **Missing** | Everything. `recorder.text()` output goes straight into the turn. Wake-prefix stripping is done ad hoc and repeatedly by four different regexes that disagree: `voice/loop.py` `_WAKE_RE`, `brain/agent.py:158` `_WAKE_PREFIX` (which has to allow `haze` as a mis-hear of "hey"), `dispatch/log.py:176` `_WAKE_STRIP`, `tools/confirm.py` (none — it takes raw text). There is no homophone repair, no number/unit normalization, no app-name snapping against `appindex`, and no record of any edit. |
| **Because** | n/a |

**This is the single highest-value new hook.** Once normalization exists as one
function, `raw → normalized` with a list of applied rules becomes the first
`because` in the trace, and every downstream matcher stops re-solving the same
problem.

### Stage 3 — Lane routing

| | |
|---|---|
| **Logged** | `~` The label only. |
| **Where** | `smartlane.jsonl.lane` and `.route_reason` (duplicate), `thoughts.log_turn`, `print("[turn] lane=…")` |
| **Missing** | **Which matcher fired, and which ones were considered.** The keyword fast path is ~30 regexes in `voice/loop.py` (`_planner_goal:137`, `_desktop_intent`, screen intents around :299-:340, file/search/email/calendar/learning gates :424-:541). Exactly one wins; the trace records neither the winner's identity nor the losers. Also missing: the smart-lane decision. `brain/agent.py:309` `_wants_smart_lane` returns False for five distinct reasons — flag off, action word present, no search intent, under 9 words, `search_router.is_complex` said no — and all five collapse to the same unlogged `False`. Same for `_is_smalltalk` (`agent.py:136`) and `_is_live_data_question` (`agent.py:161`), each of which can silently divert a turn. |
| **Because** | `✗` |

### Stage 4 — Skillcache lookup

| | |
|---|---|
| **Logged** | `✗` — **not in this tree.** |
| **Where** | branch `feat/skill-cache` only (`skillcache/log.py`, 55 L, with a documented cosine-band schema). `Jarvis/skillcache/` holds orphan `.pyc` and no source. |
| **Missing** | If skillcache is harvested, its hit/miss/quarantine decision and the cosine score must land in the *same* row as the rest of the turn, not a sibling file. |
| **Because** | n/a |

### Stage 5 — Skillresearch trigger

| | |
|---|---|
| **Logged** | `✗` — **not in this tree** (branch `feat/skill-research`, `skillresearch/log.py`, 59 L, plus `budget.py`). |
| **Missing** | Same as stage 4. Note its `plan.py` validator is the piece V6_PLAN wants for the planner lane; if that lands, its accept/reject verdict per step is a `because` we must capture. |
| **Because** | n/a |

### Stage 6 — Prompt build / tools_offered

| | |
|---|---|
| **Logged** | `✗` |
| **Where** | nowhere |
| **Missing** | **The most consequential unlogged decision in the system.** `brain/agent.py:171` `_schemas(search_ok)` returns 48 schemas — or 51 when `_SEARCH_INTENT` matched the utterance. Nothing records which. When a turn "should have searched and didn't", the trace cannot distinguish *the gate was closed* from *the model chose not to call it*. Also unlogged: the resolved system prompt identity (`PERSONA` free vs terse — `brain/llm.py:50`), `think` on/off (`MAIN_BRAIN.resolve_thinking`, `model_config.py:53`), `num_ctx`, working-memory depth (`len(llm.messages)`), and whether `memory_budget.maybe_trim()` fired this turn (`loop.py:1271`, silently). |
| **Because** | `✗` |

### Stage 7 — Model output

| | |
|---|---|
| **Logged** | `~` |
| **Where** | `smartlane.jsonl.spoken_reply` (final text), `.model` (`MODEL_ID`) |
| **Missing** | The model's **first** response is never kept. The turn may go: chat → tool_calls → execute → second chat for the wrap-up (`agent.py` flow, documented at line 15). Only the last reply survives. Also lost: the refusal-retry (`_REFUSAL_RE`, `agent.py:122`) — when a refusal is caught and the model is re-prompted, neither the refusal nor the fact of a retry is recorded. Same for the URL sanitiser (`_sanitize_url:209`), which prints `[agent] dropped un-requested url …` to stdout and returns a decline; the trace shows only the decline. Token counts and tokens/sec **are** computed (`brain/llm.py:63` `_publish_stats` reads `eval_count` / `eval_duration`) and published to the HUD — then thrown away. |
| **Because** | `✗` |

### Stage 8 — Per-step execution

| | |
|---|---|
| **Logged** | `✓` for *what*, `~` for fidelity, `✗` for *why*. |
| **Where** | `registry.run` → contextvar buffer (`registry.py:97-107`) → `trace.tool_calls[]` with `name`, `args`, `real_result`, `ok` (note: `ok` is recorded in the buffer but **dropped** by `make_record`, which keeps only three keys — it survives indirectly inside `outcome`). |
| **Missing** | Per-call **latency** (nothing times a tool call). Per-call **ordering vs. the model's request** (a tool that raised before running looks the same as one that ran and failed, apart from the message text). The **args truncation** problem in §0. The confirm gate is invisible: `tools/confirm.stage` returns a question string that becomes the "tool result", so a staged action and a completed action are indistinguishable in the trace, and the later resolving `yes` lands in a *different* row with no link back (`loop.py:898` `state_bus.event("confirm-gate resolved")` is the only marker and it is not persisted). |
| **Because** | `✗` |

### Stage 9 — Honesty chokepoint

| | |
|---|---|
| **Logged** | `~` — the *effect*, not the verdict. |
| **Where** | `dispatch/honesty.py` computes `Outcome(verdict, message)` where verdict ∈ `success/failure/unconfirmed`. The verdict is returned to the caller and **never written to any sink.** Only `trace.outcome` (`success/partial/fail`, derived separately from `ok` flags in `trace.py:67`) is persisted. |
| **Missing** | The verdict itself, and *which* `_UNCONFIRMED_MARKERS` string matched (`honesty.py:26`) — the classification is substring-based, so knowing which marker fired is the difference between a real unconfirmed and a false positive on a tool that merely used the phrase "couldn't confirm" in passing. Also: the eval-side `chokepoint` field (`fabricated_success` / `unconfirmed` / `clean`, `eval_local.py:96`) has **no production equivalent**. The grader can detect fabricated success on the holdout and cannot detect it in Neil's actual usage. |
| **Because** | `✗` |

### Stage 10 — TTS reply

| | |
|---|---|
| **Logged** | `~` The text. |
| **Where** | `spoken_reply` |
| **Missing** | Which backend spoke it (`JARVIS_TTS_BACKEND`, default `edge`, `voice/tts.py:166` — kokoro vs edge is a per-call fallback), synthesis latency, audio duration, and **whether the reply was interrupted**. Barge-in is fully implemented (`loop.py:682-733`, `state_bus.event("barge-in interrupt")`) and leaves no trace row — a turn cut off mid-sentence is logged identically to one spoken in full. |
| **Because** | `✗` |

### Stage 11 — Cross-stage (absent entirely)

- **No turn id.** Rows are correlated only by `ts`. `smartlane.jsonl`,
  `planner.jsonl`, `dispatch_log/*.jsonl` and `thoughts/` cannot be joined
  except by timestamp proximity — and `dispatch_log` deliberately uses
  *strictly-increasing synthetic* timestamps (`log.py:55` `_unique_now`) that do
  not match the trace's wall clock.
- **No latency anywhere.** Not one stage is timed. There is no way to answer
  "why did that take nine seconds" — even though the two obvious suspects are
  both known-slow and both flag-controlled (`_verify_click` sleeps 0.8 s then
  makes a full VLM round trip, ~5-10 s per click by its own docstring;
  `screen_locate` makes another).
- **No session id, no turn index, no follow-up-chain marker.** The follow-up
  window (`loop.py:1279`) produces turns that are conversationally dependent and
  structurally indistinguishable.
- **No config fingerprint.** Flip `JARVIS_CLICK_VERIFY` or `JARVIS_SMART_LANE`
  between two runs and the traces are indistinguishable.

---

## 2. Coverage summary

| Stage | What | Where | Because | Latency |
|---|---|---|---|---|
| 1 STT raw | `~` final transcript | `trace.heard` | `✗` | `✗` |
| 2 Normalization | `✗` stage absent | — | — | — |
| 3 Lane routing | `~` label only | `trace.lane` | `✗` | `✗` |
| 4 Skillcache | `✗` not in tree | — | — | — |
| 5 Skillresearch | `✗` not in tree | — | — | — |
| 6 Prompt / tools_offered | `✗` | — | `✗` | `✗` |
| 7 Model output | `~` final reply only | `trace.spoken_reply` | `✗` | `✗` |
| 8 Per-step execution | `✓` truncated | `trace.tool_calls[]` | `✗` | `✗` |
| 9 Honesty chokepoint | `~` effect only | `trace.outcome` | `✗` | — |
| 10 TTS | `~` text only | `trace.spoken_reply` | `✗` | `✗` |
| — Correlation | `✗` no turn id | — | — | — |

**Nine of eleven stages record no reason. Zero stages record latency.**

---

## 3. Spec: decision-trace v1

One JSONL row per turn, `vault/traces/decisions.jsonl` (gitignored alongside the
existing traces). **Additive** — `smartlane.jsonl` keeps being written unchanged
so nothing downstream breaks.

Every stage object carries `because: str` (one short human sentence: *why this
branch, not the others*) and `ms: int` (wall time in that stage). `null` for a
stage that did not run.

```jsonc
{
  "turn_id":   "2026-08-09T14:03:22.481Z-a3f1",   // ts + 4 hex; the join key
  "session_id":"boot-2026-08-09T13:58:11Z",
  "turn_index":7,
  "followup_of":"...-9c2e",                       // null if wake-word initiated
  "ts":        "2026-08-09T14:03:22.481Z",
  "total_ms":  4820,

  "config": {                                     // fingerprint, once per turn
    "brain_model":"qwen3:14b", "thinking":false, "num_ctx":8192,
    "stt_model":"large-v3-turbo", "stt_model_requested":"large-v3-turbo",
    "vision_model":"qwen2.5vl:7b", "tts_backend":"edge",
    "persona":"free", "smart_lane":"grok",
    "flags":{"JARVIS_PLANNER":false,"JARVIS_CLICK_VERIFY":true,
             "JARVIS_AGENT_TOOLS":true,"JARVIS_SKILLCACHE":false}
  },

  "stt":            {"raw":"haze jarvis open valorant","ms":1180,
                     "audio_ms":2100,"avg_logprob":-0.21,"wake_score":0.78,
                     "model_fallback":null,
                     "because":"openwakeword hey_jarvis 0.78 > 0.35 threshold"},

  "normalize":      {"text":"open valorant","rules":["strip_wake:haze jarvis",
                     "snap_app:valorant<-valorant"],"ms":2,
                     "because":"wake prefix matched _WAKE_RE; 'valorant' snapped
                                to appindex label at score 1.00"},

  "route":          {"lane":"desktop","matcher":"_desktop_intent",
                     "considered":["_planner_goal","_screen_intent",
                                   "_file_intent","_search_intent"],
                     "smart_lane":{"used":false,
                                   "because":"action word 'open' present"},
                     "ms":3,
                     "because":"_desktop_intent matched 'open <app>' -> app_open;
                                keyword fast path always wins over the model"},

  "skillcache":     null,
  "skillresearch":  null,

  "prompt":         {"system_id":"persona.free+agent_sys",
                     "tools_offered":48,"search_tools_offered":false,
                     "memory_messages":22,"memory_trimmed":false,
                     "prompt_tokens":1842,"ms":6,
                     "because":"_SEARCH_INTENT did not match -> gated search
                                schemas withheld (rule #6)"},

  "model":          {"replies":[{"role":"assistant","tool_calls":["app_open"],
                                 "content":"","ms":1420,
                                 "eval_count":38,"tokens_per_sec":26.8}],
                     "retries":[],                      // {reason, trigger} on refusal/url-drop
                     "ms":2610,
                     "because":"model chose app_open(name='valorant')"},

  "steps": [
    {"i":0,"tool":"app_open","args":{"name":"valorant"},
     "args_full_sha256":"c1f0…",                 // full args archived, see below
     "resolver":{"path":"appindex","label":"VALORANT","score":1.0},
     "result":"Launched RiotClientServices.exe",
     "ok":true,"honesty_verdict":"success","honesty_marker":null,
     "verified":{"kind":"process","match":true,"ms":840},
     "confirm_gate":null,                        // {staged|resolved|cancelled, ref_turn_id}
     "ms":1290,
     "because":"resolved via appindex confident match; psutil saw the process"}
  ],

  "reply":          {"text":"Launching Valorant, sir.",
                     "outcome":"success","chokepoint":"clean",
                     "because":"one tool, ok=true, verify match -> plain confirm"},

  "tts":            {"backend":"edge","voice":"en-GB-RyanNeural",
                     "audio_ms":1240,"interrupted":false,"ms":610,
                     "because":"edge available; no barge-in"}
}
```

### Field-level notes

- **`args_full_sha256` + a sidecar.** Do not widen the 200/600-char caps in
  `registry._trace_args` — the caps are what keep the queue cheap. Instead write
  full payloads for **structured** tools (`screen_locate`, `screen_describe`,
  `window_list`, `folder_list`) to `vault/traces/payloads/<turn_id>/<i>.json`
  and reference them by hash. This is what makes the v5 grader's
  `element_id ∈ previous screen_locate` check runnable against **production**
  traces, not just synthetic ones.
- **`considered`** on `route` is the list of matchers that were *evaluated and
  declined*, not all 30 — cheap to collect if the matchers are called through one
  helper, expensive if each keeps its own `if`. That refactor is the real cost of
  this phase (see §5).
- **`honesty_marker`** records *which* `_UNCONFIRMED_MARKERS` substring matched.
  Without it an unconfirmed verdict is unfalsifiable.
- **`chokepoint`** mirrors `eval_local.py:96`'s vocabulary
  (`clean` / `unconfirmed` / `fabricated_success`) deliberately, so the same
  fabricated-success detector can run over production traces and over the
  holdout. Today it exists only on the eval side.
- **`config.stt_model_requested` vs `stt_model`** exposes the silent
  fallback ladder (`stt.py:108`).
- **`followup_of`** makes the conversation graph reconstructible.

---

## 4. Where each hook lives

| # | Hook | File | Protected? |
|---|---|---|---|
| H1 | `dtrace.begin(session, index)` → turn_id; `dtrace.finish()` → write row | **new** `dispatch/dtrace.py` | no |
| H2 | stage 1 fields | `voice/loop.py` at the `recorder.text()` / `listen_for_followup` return | no |
| H3 | **new normalization function** + its rule list | **new** `voice/normalize.py`, called once in `voice/loop.py` right after H2 | no |
| H4 | `route.matcher` / `considered` | `voice/loop.py` ~:900-1180 (the intent block) | no |
| H5 | `route.smart_lane.because` | `brain/agent.py:309` `_wants_smart_lane` — needs to return a reason, not a bool | **YES — `brain/`** |
| H6 | `prompt.tools_offered` / `search_tools_offered` | `brain/agent.py:171` `_schemas` | **YES — `brain/`** |
| H7 | `model.replies[]` / `retries[]` | `brain/agent.py` respond flow (refusal retry, url sanitiser) | **YES — `brain/`** |
| H8 | per-step `ms`, `ok`, full-payload sidecar | `tools/registry.py:83` `run` (already the choke point — extend `_trace_args`, add a timer) | no |
| H9 | `honesty_verdict` / `honesty_marker` | `dispatch/honesty.py:47` `run_tool_honestly` | no |
| H10 | `steps[].verified` | `tools/desktop.py:319`, `tools/screen_control.py:231` — both must return a structured result, not prose | no |
| H11 | `confirm_gate` | `tools/confirm.py:44/59` `stage`/`resolve` — needs the turn_id of the staging turn | no |
| H12 | `tts` fields, `interrupted` | `voice/tts.py`, `voice/loop.py:682-733` barge-in | no |
| H13 | `config` fingerprint | `dispatch/model_config.py:124` `summary()` already returns most of it — extend, do not duplicate | no |
| H14 | `model.eval_count` / `tokens_per_sec` | `brain/llm.py:63` `_publish_stats` already computes both; tee into the trace | **YES — `brain/`** |

### Protected-file touches — explicit authorization required

**Four of fourteen hooks are inside `brain/`** (H5, H6, H7, H14 —
`brain/agent.py` and `brain/llm.py`). Per the standing rule these are untouched
in this audit and must be signed off individually.

They are also the four hooks with the highest information value: `tools_offered`
and the smart-lane reason are the two decisions most often blamed when a turn
misbehaves. Two mitigations, in preference order:

1. **Ask for the four-hook sign-off.** They are additive, read-only in effect
   (append to a context object, change no control flow), and total maybe 25
   lines. This is the honest recommendation.
2. **Fall back to the `dispatch/safe_tools.py` precedent** — that module already
   solves "read `brain/agent._SAFE_TOOLS` without editing `brain/`" by importing
   it read-only (`safe_tools.py:18`, with the comment *"read-only: we never
   assign to it"*). A `dispatch/dtrace.py` can recompute `len(_schemas(search_ok))`
   and re-evaluate `_SEARCH_INTENT` from outside, and can reproduce
   `_wants_smart_lane`'s five conditions by inspection. This recovers H5 and H6
   **derivatively** at the cost of duplicating logic that can silently drift —
   acceptable as a bridge, not as the end state. H7 (retries) and H14 (token
   counts) cannot be recovered from outside at all.

Note that `feat/skill-cache` and `feat/skill-research` **already carry
authorized `brain/agent.py` hook sites** (+46/−4 and +38/−1; the skillresearch
commit message says "the authorized agent.py hook-site extension"). If those
branches are harvested, the `brain/agent.py` edit is happening anyway — bundling
H5-H7 into that same reviewed change is cheaper than two separate sign-offs.

---

## 5. `trace_review.py` — the pretty-printer

`training/trace_review.py`. Read-only over `vault/traces/decisions.jsonl`. Never
imports the runtime.

```
python trace_review.py --last 10                  # ten most recent turns, compact
python trace_review.py --turn 2026-08-09T14:03:22.481Z-a3f1   # one turn, full
python trace_review.py --last 50 --lane screen    # filter by lane
python trace_review.py --last 50 --failed         # outcome != success
python trace_review.py --last 50 --slow 5000      # total_ms above threshold
python trace_review.py --turn <id> --json         # raw row, for piping
```

Default `--turn` rendering — the shape that makes a bad turn obvious in one
screen:

```
turn a3f1  2026-08-09 14:03:22  session boot-13:58:11  #7  4820ms  outcome=success

  stt          1180ms  "haze jarvis open valorant"     logprob -0.21  wake 0.78
               ↳ openwakeword hey_jarvis 0.78 > 0.35 threshold
  normalize       2ms  "open valorant"                  [strip_wake, snap_app]
               ↳ wake prefix matched; 'valorant' snapped to appindex @ 1.00
  route           3ms  lane=desktop  matcher=_desktop_intent
               ↳ matched 'open <app>'; keyword fast path wins over the model
                 considered: _planner_goal _screen_intent _file_intent _search_intent
                 smart_lane: no — action word 'open' present
  prompt          6ms  48 tools  search=NO  mem=22msgs  1842tok
               ↳ _SEARCH_INTENT no match -> gated search withheld (rule #6)
  model        2610ms  qwen3:14b think=off  38tok @ 26.8 t/s  -> app_open
               ↳ model chose app_open(name='valorant')
  step 0       1290ms  app_open{name:valorant}  ok  honesty=success
               ↳ resolved via appindex (VALORANT, 1.00); psutil saw the process
                 verify: process match=true (840ms)
  reply                "Launching Valorant, sir."   chokepoint=clean
  tts           610ms  edge/en-GB-RyanNeural  1240ms audio  not interrupted

  ── time ─────────────────────────────────────────────────
  stt ████████░░░░░░░░ 1180   model ████████████████ 2610
  step0 ██████████ 1290 (verify 840)   tts ████ 610
```

Deliberate design points:
- The `↳` line is always the stage's `because`. Reading down the arrows *is* the
  explanation of the turn.
- The time bar is the whole point of adding latency; it should be visible without
  a flag.
- `--last N` collapses each turn to one line (`turn_id · lane · matcher ·
  outcome · total_ms · heard[:40]`) with `!` marking `outcome != success` and `⏱`
  marking `total_ms` above the p90 of the window.
- `--failed` and `--slow` are the two queries actually used when debugging;
  making them flags avoids re-deriving jq incantations.

---

## 6. Why this is Phase 0

Every remaining v6 phase is a decision the trace cannot currently see:

| v6 phase | The question the trace must answer |
|---|---|
| Manifest + resolvers | which resolver matched, at what score, and what lost |
| Fuzzy file search across drives | which root/drive was searched, why that candidate ranked first |
| Perception | what `screen_locate` actually returned — **needs the payload sidecar** |
| Verify-after-step | `match: true/false` per step and what the replan chose instead |
| Planner lane | which lane planned it, which steps the validator rejected and why |
| STT normalization | `raw` vs `normalized` and which rule changed what |

Build the instrument first or debug all six blind. It also has a compounding
side effect: `decisions.jsonl` with `because` on every stage is a strictly better
distillation corpus than `smartlane.jsonl`, and `training/teacher/grade_v5.py`'s
screen checks can be pointed at production traces the day the payload sidecar
exists.

**Cost driver, stated plainly:** the schema is easy; H4's `considered` list is
not. Collecting "which matchers declined" requires routing ~30 independent `if`
branches in `voice/loop.py` through one dispatch helper. If that refactor is too
large for Phase 0, ship v1 with `matcher` (the winner) and omit `considered` —
the winner alone answers most questions, and `considered` can be added when the
matcher table is built for the manifest work anyway.
