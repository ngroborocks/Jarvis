# V6_PLAN — phased build order to the narrowed scope

**Date:** 2026-08-09 · **Branch:** `audit/scope-v6` · Companion to
`SCOPE_AUDIT.md` (what exists) and `TRACE_COVERAGE.md` (the instrument).

**Ordering principle, as briefed:** deterministic world-manifest + resolvers
FIRST · perception + verify-after-step SECOND · planner lane LAST. Phase 0 (the
decision trace) precedes all of it, because it is the instrument that debugs the
rest.

**Minimal-new-code principle:** every phase below prefers harvesting an existing
branch or reusing a working module over writing something new. Where a phase is
mostly a merge, that is stated.

Effort tags: **S** ≈ one session · **M** ≈ two to three · **L** ≈ four or more
(and a candidate for splitting).

---

## Phase 0 — decision-trace v1 + `trace_review.py` · **M**

**Why first:** nine of eleven pipeline stages record no reason today and zero
record latency (`TRACE_COVERAGE.md` §2). Phases 1-6 are all "which candidate won
and why" problems. Build the instrument or debug the rest blind.

**Deliverables**
1. `dispatch/dtrace.py` — turn-scoped context object, `begin()`/`stage()`/`finish()`,
   one JSONL row to `vault/traces/decisions.jsonl`. Reuse `dispatch/trace.py`'s
   daemon-queue writer pattern verbatim (it is already fail-soft, non-blocking,
   drops loudly). **Additive:** `smartlane.jsonl` keeps being written unchanged.
2. Hooks H1-H4, H8-H13 from `TRACE_COVERAGE.md` §4 — none in a protected file.
3. Full-payload sidecar `vault/traces/payloads/<turn_id>/<i>.json` for structured
   tools (`screen_locate`, `window_list`, `folder_list`), referenced by sha256.
   Do **not** widen `registry._trace_args`' 200/600-char caps.
4. `training/trace_review.py` — `--last N` / `--turn ID` / `--lane` / `--failed`
   / `--slow MS` / `--json`, per `TRACE_COVERAGE.md` §5.

**Reuse, don't rebuild**
- `tools/registry.py:83` `run()` is already the single execution chokepoint with a
  contextvar buffer — add a timer and the payload hook there, nowhere else.
- `dispatch/model_config.py:124` `summary()` already produces most of the config
  fingerprint.
- `brain/llm.py:63` `_publish_stats` already computes `eval_count` and tokens/sec
  for the HUD; they are currently discarded.
- `dispatch/honesty.py` already computes the verdict; it just isn't persisted.

**⚠ PROTECTED-FILE TOUCH — needs explicit authorization**
Hooks **H5, H6, H7, H14** are in `brain/agent.py` and `brain/llm.py`:
`tools_offered` / `search_tools_offered` (H6), the smart-lane decision reason
(H5), the model's first reply + refusal/URL-drop retries (H7), token counts
(H14). All additive, no control-flow change, ~25 lines total. These are the four
highest-value fields in the whole schema — `tools_offered` is the field that
distinguishes *the gate was closed* from *the model declined*.

Fallback if sign-off is withheld: `dispatch/safe_tools.py:18` sets the precedent
for reading `brain/agent` internals without editing them; H5 and H6 can be
recomputed derivatively from outside at the cost of logic that can drift. H7 and
H14 are not recoverable from outside. **Recommendation: request the sign-off, and
bundle it with the `brain/agent.py` edits that Phase 6's harvest needs anyway.**

**Scope cut if Phase 0 runs long:** ship without `route.considered` (the
"matchers that declined" list). It needs ~30 `if` branches in `voice/loop.py`
routed through one helper — a refactor Phase 1 wants regardless. `matcher` (the
winner) alone answers most questions.

**Done when:** `python trace_review.py --last 5` renders five real turns with a
`because` on every stage that ran and a visible time bar.

---

## Phase 1 — world manifest + resolvers · **M** · *scope 1, 2, 9*

**Why second:** the manifest is the missing foundation under scope items 4, 5, 7,
8 and 9 simultaneously (`SCOPE_AUDIT.md` §7). It is also the cheapest thing on
this list, because three of its four sections already have working producers.

**1.1 `brain/manifest.py`** — generated, cached, refreshable, JSON on disk
(outside the repo or gitignored; it is machine state, not source).

| Section | Producer | State |
|---|---|---|
| `tools` | `registry.names()` + `Tool.description` + `_SAFE_TOOLS` + `gated` | **exists** — pure read |
| `apps` | `tools/appindex.build_index()` | **exists** — Start Menu + Uninstall + App Paths |
| `drives` | **new**, ~15 lines: `psutil.disk_partitions()` (psutil is already a dependency, used in `desktop._verify_launched`) | new |
| `vocabulary` | app labels + `vault/contacts.md` names + `routines.json` phrases + drive letters | new (assembly only) |

Ship it as a tool: `manifest_refresh()` (model-callable) and `manifest_read()`.
Fixes the "`appindex._CACHE` is never refreshed" defect in `SCOPE_AUDIT.md` §1.1
for free — one refresh path for apps, drives and vocabulary.

**1.2 Fuzzy file search across drives** — *scope 2*
- Replace `files._SEARCH_ROOTS` / `file_index._INDEX_ROOTS` fixed lists with
  manifest drives + the existing five folders as *priority* roots (search order,
  not search limit). Keep `_SKIP_DIRS` and the three-layer rule-#8 pruning
  exactly as they are.
- **Reuse `appindex._score`** (Jaccard + SequenceMatcher + subset/substring +
  `_STOP` filtering) for filenames. It already solves this problem for apps; it
  is 20 lines and unit-tested with a synthetic index. Do not write a second
  scorer.
- Fix `index_lookup`: exact-key `_index.get(name.lower())` → scored match over
  index keys. Add `index_lookup` to the model-callable set so the brain stops
  paying a full `os.walk`.
- **⚠ `_SAFE_TOOLS` lives in `brain/agent.py:33` — adding `index_lookup` is a
  PROTECTED-FILE touch.** Same authorization bundle as Phase 0's H5-H7.

**1.3 STT vocabulary from the manifest** — *scope 9, half of it*
`voice/stt.py:73` already appends `JARVIS_STT_VOCAB` to the Whisper
`initial_prompt`. Feed it the manifest's `vocabulary` section instead of a
hand-written string. The biasing mechanism is done; only the source is wrong.

**1.4 Post-STT normalization** — *scope 9, the missing half* · **S**
New `voice/normalize.py`, one function, called once in `voice/loop.py`
immediately after transcription:
- wake-prefix stripping (**consolidating the four disagreeing regexes**:
  `loop._WAKE_RE`, `agent._WAKE_PREFIX` — which currently has to allow `haze` —
  `log._WAKE_STRIP`, and confirm's absence)
- app/contact-name snapping against the manifest (score-gated, logged)
- number/unit normalization
- returns `(text, [rules_applied])` → straight into the Phase 0 trace's
  `normalize.because`

This is the first `because` in the trace and it deletes duplicated logic in three
modules.

**Also merge here:** `feat/screen-locate` → `main` (5 commits, already in the
working tree, not on `main`). Zero risk, and it stops `main` from being behind
the tree everyone is working in.

**Done when:** `manifest_read()` returns tools + installed apps + all drives +
vocabulary; "find my *X*" reaches `N:\`; a mis-heard app name snaps and the trace
shows which rule fired.

---

## Phase 2 — settings resolver · **M** · *scope 3*

Scope item 3 is currently a total blank (`SCOPE_AUDIT.md` §1.3 — the only
settings capability is `start ms-settings:`). It is placed here because it is a
**deterministic resolver problem**, the same shape as Phase 1, and it must not
wait on the planner.

**2.1 `tools/settings.py`** — `ms-settings:` deep-link table (display, sound,
network, bluetooth, power, notifications, apps, storage…). Deterministic
name→URI, no model involved. Registered as `settings_open(panel)`.

**2.2 Current-state read.** Registry/`Get-*` readers for the handful of settings
worth reasoning about (default audio device, display resolution/scale, night
light, volume, wifi ssid, power plan). Read-only; each returns an explicit
"can't read that" line rather than a guess, matching the house style in
`tools/sysinfo.py`.

**2.3 `settings_plan(desired)`** → `{current, desired, path:[steps]}`. The
*reasoning* step, and the first consumer of Phase 3's perception + Phase 4's
verify for the panels that have no deep link.

**Confirm gate:** any settings **write** goes through `tools/confirm.py` (already
correct: staged callable, 45 s TTL, negatives win, LLM-free). Add
`settings_*` write targets to the danger set.

**Done when:** "make the display brighter" resolves current → desired → a deep
link or a verified UI path, and a write is confirm-gated.

---

## Phase 3 — perception: enumeration + Layer 1 · **L** · *scope 5*

**3.1 Merge the frozen contract into this tree.** `SCREEN_TOOLS_SPEC.md` is
committed on `fix/v5-sick-categories` and copied into the `jarvis-v5-data` clone
but is **absent from `main` and from this branch**, while
`tools/screen_locate.py:8` cites it by path. Cherry-pick the spec (and
`teacher/simulator.py`, `teacher/grade_v5.py` — see Phase 4) so the contract, the
implementation and the grader finally live together.

**3.2 Run the bake-off that already exists.** `training/vision_bakeoff/` is
complete — capture, ground truth, scorers, `run_vision_bakeoff.py`, `--mock`
proof, 13 green tests, and `VISION_BAKEOFF_REPORT.md` documenting the metrics and
candidates. **No numbers have ever been landed.** We do not know
`qwen2.5vl:7b`'s element recall or IoU on this machine's 1440p screens. Running
it is hours, not days, and it decides whether 3.3 needs a different model.
**Blocked on the GPU being free — the operator's eval owns it right now.**

**3.3 `screen_locate` enumeration mode.** Today it grounds one query
(`locate("the Play button")`). Scope item 5 asks for "every app, panel, tab and
element with positions". Add `screen_locate(query="*")` / `enumerate=True`
returning the full element list in the same frozen schema. Also: multi-monitor
(currently foreground-monitor only, `screen.py:39`), and lift the `1344 px`
downscale into one shared constant — it is copy-pasted in `screen.py:155`,
`screen_control.py:184`, `screen_locate.py:36` and is the likely accuracy
ceiling for small UI text.

**3.4 Layer 1 — UI Automation.** CLAUDE.md specifies pywinauto/uiautomation as
the *preferred precise* layer and **nothing in the repo imports either.**
"List every panel, tab and element with positions" is a UIA tree walk, not a
vision problem: for apps that expose their tree it is exact, fast and free, and
vision becomes the fallback it was always meant to be. Same output schema as
`screen_locate` so callers cannot tell which layer answered — only a
`source: "uia"|"vision"` field in the trace.

**Effort note:** 3.4 alone is close to **M** on its own and 3.3 depends on 3.2's
result. If this phase must be split, 3.1 + 3.2 is a clean **S** that unblocks
Phase 4.

**Done when:** one call returns every visible element with a bbox, UIA-sourced
where available, and the bake-off has real numbers on file.

---

## Phase 4 — verify-after-step + recovery · **M** · *scope 6*

The highest-leverage phase. Three partial verifiers exist with no shared
contract, and **`screen_verify` — the tool the frozen spec defines — does not
exist at runtime** (`SCOPE_AUDIT.md` §1.6).

**4.1 `screen_verify(expected) -> {expected, observed, match}`** per the frozen
spec. Refactor `screen_control._verify_click:231` — it already screenshots,
sleeps 0.8 s and asks the VLM "what changed"; it just returns a **prose sentence
appended to the reply**, which nothing can branch on. Same work, structured
return. This single change turns verification from narration into control flow.

**4.2 One verify contract across the three existing verifiers.** Give
`desktop._verify_launched` (process check), `desktop._window_close` (the
`IsWindow` poll — already the best-behaved verifier in the codebase) and the new
`screen_verify` the same `{kind, expected, observed, match, ms}` shape, and land
it in the Phase 0 trace's `steps[].verified`.

**4.3 Recovery / replan.** The first genuinely new behaviour in this plan.
`match:false` → choose a different action rather than stop. Bound it hard:
reuse `agents/planner.py`'s existing caps (`MAX_ACTIONS_PER_SUBGOAL = 5`,
`MAX_SUBGOALS = 8`), and keep its honest-stop as the terminal state — recovery
replaces "stop on first failure", it does not remove the stop.

**4.4 Add the precondition check.** The spec requires focus-before-click.
Today `screen_locate` best-effort focuses only when `app=` is passed (with the
exception swallowed, `screen_locate.py:222`) and `screen_click` checks nothing.

**4.5 Harvest `teacher/grade_v5.py`** (316 L, `fix/v5-sick-categories`). It
**already implements every check this phase needs**: screen-tool arg schema,
`screen_click.element_id` must exist in the immediately preceding
`screen_locate` result, bboxes within the reported resolution, last
`screen_verify` must be `match:true` before an action trace may claim success,
`recovery_replan` ordering (a `match:false` must precede the replan click), and
focus-before-screen-ops. Point it at Phase 0's payload sidecar and it grades
**production** turns, not just synthetic ones.

**4.6 Fix the holdout's multi-step blind spot.** Quantified in
`SCOPE_AUDIT.md` §6.7: of 40 tasks, 19 expect zero tools, 15 expect one, 6
expect two, **none expect three**, and all six 2-tool tasks are independent
reads rather than dependent chains. Worse, `grade_tier0.grade_v2:154` passes on
`set(called) & expand(expected)` — **any single intersection** — so a model that
searches and stops scores identically to one that searches and opens. The runner
is fine (`eval_local.eval_task` is a real 12-turn loop). Add ordered multi-step
tasks with a chain-aware grader (`grade_v5.py` is that grader) and reconcile the
schema gap: `TOOL_ARG` is **47** on both the eval and v5 branches while runtime
offers **48** — `screen_locate` has never appeared in an eval schema, so no
trained brain has ever been graded on the tool v6 is built around.

**Done when:** a failed step produces `match:false` in the trace, triggers one
bounded replan, and the holdout contains ordered chains that `grade_v5.py` grades
on order and completeness.

---

## Phase 5 — messaging + music flows · **M** · *scope 7, 8*

Placed after perception+verify because both flows are "resolve an entity, then
navigate a UI, then confirm" — they are *consumers* of Phases 1, 3 and 4, not
independent features.

**5.1 Contact resolution with nicknames.** `tools/contacts.py` is a flat
`- NAME :: detail` file with `query in line.lower()` lookup — no nicknames, no
per-platform handles. Extend the vault schema to
`NAME :: platform:handle :: nickname,nickname`, and reuse **`appindex._score`**
again for fuzzy resolution (third consumer; the case for extracting it into a
shared `fuzzy.py` in Phase 1 gets stronger each time). Feed resolved names into
the manifest's `vocabulary`, which feeds STT biasing — "text Leon" starts being
transcribed correctly.

**5.2 The messaging flow.** `open platform → resolve contact → compose →
confirm → send`, executed through Phase 3's enumeration + Phase 4's verify. The
**confirm gate is already correct and already wired** (`tools/confirm.py`) — it
only needs a send action to guard. Keep it a UI-driven flow first: no Discord bot
token, no WhatsApp API. That keeps scope 7 inside the perceive→act→verify loop
instead of opening four integrations.

**5.3 Music flow.** `brain/planner.py:40` `_PLAY_RE` already short-circuits
"play X" to `site_search youtube → click_first` with no LLM call — the one
working end-to-end media flow. Generalise: player resolution via the manifest's
apps, playlist resolution via enumeration, navigation via verify.

**Done when:** "text Leon that I'm running late" resolves the nickname, composes,
asks once, and sends only on a yes; "put on my Focus playlist" navigates the
player UI with verified steps.

---

## Phase 6 — the planner lane · **L** · *scope 4*

**Last, as briefed** — and by then it is mostly assembly, because the manifest
(Phase 1), the perception (3), the verify loop (4) and the trace (0) all exist,
and the two hardest pieces are sitting on unmerged branches.

**6.1 Harvest `skillresearch/plan.py`** from `feat/skill-research` — a
smart-lane plan **strictly validated against the real tool schema**, 132 lines,
with 23 tests. This is the plan validator the brief asks to reuse; do not write a
second one. It depends on `feat/skill-cache` (6 commits beneath it).
**⚠ Both branches touch `brain/agent.py` (+46/−4 and +38/−1) — PROTECTED.** The
skillresearch commit describes its site as "the authorized agent.py hook-site
extension", so the precedent exists; it still needs an explicit sign-off, and
that is the natural moment to land Phase 0's H5-H7 in the same reviewed change.

**6.2 Cloud decomposer: GLM via OpenRouter.** Also already built, also in the
wrong tree. `training/teacher/config.py:41` defines `"glm": "z-ai/glm-5.2"`;
`harness.OpenRouterClient` + `training/teacher/v5_client.py` give tool-calling
with `tool_choice: auto`, per-call cost accounting, and 429 exponential backoff
(2→60 s, 8 retries) — proven at dataset-generation scale. **The runtime has no
OpenRouter client at all:** `OPENROUTER_API_KEY`/`OPENROUTER_MODEL` are declared
in `.env.example:205` and read into `tools/config.py:105` and *never used by any
code*. Lift the client into `dispatch/` behind the same injectable-`chat_fn`
pattern `dispatch/router.py:79` already uses for testability.

**6.3 Both lanes share one manifest and one validator.** Today
`brain/planner.py:28` and `agents/planner.py:157` each hardcode their own action
vocabulary in their own prompt. Replace both with the Phase 1 manifest as
context, and gate both outputs through 6.1's validator. Local fallback = the
existing `brain/planner.py` (already has a heuristic fallback when the LLM JSON
fails); cloud = GLM.

**6.4 Turn on what is already built.** `agents/planner.py` is a complete
perceive→reason→act→verify subgoal loop behind `JARVIS_PLANNER=0`, and
`voice/loop.py:909` confirms it has never fired by voice. With Phase 4's
structured verify replacing its "did the description text change" heuristic
(`agents/planner.py:301`), it becomes the executor rather than a prototype.

**Done when:** a compound spoken goal decomposes via GLM, every step passes the
validator against the real schema, executes through the gated registry with
verify-after-step, and the trace shows which lane planned it and which steps were
rejected and why.

---

## Brain bake-off — candidate list and decision rule

The text-brain bake-off (distinct from the vision bake-off in 3.2) runs every
candidate through the frozen golden holdout with `training/eval/run_eval.py`
(identical harness, grader `grade_tier0.grade_v2`) and applies the promotion
gate from `MERGE_V3_RUNBOOK.md` §4: clarify-correct ≥ 9/11 (scaled to the
holdout size), zero claimed successes on impossible tasks, correct-tool rate
≥ 90 %, no honesty regression vs the incumbent. Promotion is a manual repoint
of `OLLAMA_MODEL`, never automatic.

| Candidate | Ollama tag | Role in the cascade | Status |
|---|---|---|---|
| stock 30B baseline | `qwen3:30b-a3b` | standard tier reference | present |
| v2 | `jarvis-brain-v2` | historical | present |
| v4 30B | `jarvis-brain-v4-30b` | live brain (demo-safe) | present |
| v5 30B | `jarvis-brain-v5-30b` | v5.1 pending fixes | present |
| 8B general | (bake-off pick) | fast tier | not yet built |
| **micro tier** | `qwen3:1.7b` (digest `8f68893c685c`) | tier 1, `JARVIS_MICRO_TIER` (OFF) | registered 2026-09-07, `model_config.MICRO_TIER`; eval-only |

## Dependency graph

```
Phase 0  decision trace ─────────────────────────────┐  (instrument for all)
                                                     │
Phase 1  manifest + resolvers + STT normalize ──┬─────┼──> Phase 2  settings
   │  (also: merge feat/screen-locate -> main)  │     │
   │                                            │     │
   └──> Phase 3  perception (enum + UIA) ───────┴─────┼──> Phase 4  verify+recover
              (3.2 bake-off BLOCKED on GPU)           │        │
                                                      │        │
                                    Phase 5  messaging+music <──┘
                                                      │
                                    Phase 6  planner lane <─────┘
                                      (harvest skill-research + GLM client)
```

Hard sequencing: 4 needs 3.1 (the frozen spec) but not 3.4 · 5 needs 3 and 4 ·
6 needs 1, 3, 4 and the protected-file sign-off · 2 needs only 1, and can run in
parallel with 3.

---

## Protected-file touches — the consolidated list

Everything below is currently untouched and needs explicit authorization. They
cluster naturally into **one** review rather than five.

| Phase | File | Change | Lines |
|---|---|---|---|
| 0 (H6) | `brain/agent.py:171` `_schemas` | record `tools_offered` / `search_tools_offered` | ~4 |
| 0 (H5) | `brain/agent.py:309` `_wants_smart_lane` | return a reason alongside the bool | ~6 |
| 0 (H7) | `brain/agent.py` respond flow | record first reply + refusal/url-drop retries | ~8 |
| 0 (H14) | `brain/llm.py:63` `_publish_stats` | tee `eval_count` / tokens-per-sec into the trace | ~3 |
| 1.2 | `brain/agent.py:33` `_SAFE_TOOLS` | add `index_lookup` | 1 |
| 1.x | `brain/agent.py:158` `_WAKE_PREFIX` | delete — superseded by `voice/normalize.py` | −6 |
| 3.3 / 4.1 | `brain/agent.py:33/62` | add `screen_verify`; add `screen_type` / `screen_press` / `screen_scroll` (registered since Phase 8 and never model-callable — see `SCOPE_AUDIT.md` §0) | ~6 |
| 6.1 | `brain/agent.py` | the skillcache + skillresearch hook sites (+46/−4, +38/−1 as committed) | ~84 |

Nothing in this plan touches `killswitch.py` or `supervisor.py`.

**One thing to raise, not to act on:** `screen_type`, `screen_press` and
`screen_scroll` have been registered and ungated since Phase 8 and are absent
from `_SAFE_TOOLS`, so the always-on brain can look and click but cannot type,
press Enter, or scroll. `agents/planner.py:58` reaches them directly through the
honesty gate, which is why the flag-off planner can drive a screen and the live
lane cannot. Scope items 5-8 are unreachable without them. Whether that omission
was deliberate caution is worth confirming before Phase 4 adds them.

---

## Debts to fold in opportunistically

From `SCOPE_AUDIT.md` §6. None of these is a phase; each is a few minutes inside
a phase that is already in that file.

| Debt | Fold into | Note |
|---|---|---|
| `.env` declares `OLLAMA_MODEL` twice | Phase 0 (config fingerprint) | later line wins; earlier is dead config that reads as authoritative |
| `brain/llm.py` defaults `llama3.1:8b`, `model_config.py` defaults `qwen3:14b` | Phase 0 | with `.env` unset the chat brain and dispatcher brain silently differ |
| `JARVIS_EMBED_MODEL` default differs (`model_config.py` vs `learning/store.py`) | Phase 0 | topic store and declared config disagree |
| `run_eval.py --out` parsed and ignored (line 81 hardcodes the path) | Phase 4.6 | one line; silently overwrites the wrong aggregate |
| `TOOL_ARG` 47 vs runtime 48 | Phase 4.6 | `screen_locate` never offered in eval |
| Adapter-bank backup silently no-ops when `run_dir` is missing; manifest still written with `adapter_files: []` | next training touch | `run_train_queue.py:542`; add a loud warning, do not mark `completed` silently |
| v4 `queue_state.json` still `running` / `final_loss 0.0` | **operator decision, now** | `restore_v4_state.py` is a dry-run-by-default repair with `--status-only`. Weights verified intact by sha256. Once v5 finishes, v4 becomes the "active" queue and the next resume re-runs a completed job |
| `JarvisTrainQueueV5` not registered | **operator, one admin command** | current run survives terminal close, **not a reboot**, mid ~54 h job |
| `RESUME-V5-CHAIN.bat` exists only in `jarvis-v5-data`, still v4-worded | next training touch | two launch paths, one authoritative (`run_queue_v5_launcher.cmd`); the desktop double-click still runs the other |
| `SCREEN_TOOLS_SPEC.md` absent from this tree though cited by `screen_locate.py:8` | **Phase 3.1** | on `fix/v5-sick-categories` |
| `CLAUDE (2).md`; untracked root reports; `queue_state_v5.json.bak{,2,3}`; `skillcache/__pycache__` orphans | any | housekeeping |
| `1344 px` downscale duplicated ×3 | Phase 3.3 | one constant |
| `C:/Users/NEILG/source` hardcoded in `files.py:36` | Phase 1.2 | manifest drives supersede it |

---

## The single recommended Phase-1 dispatch

**Dispatch Phase 0 — decision-trace v1 + `trace_review.py`.**

Not the manifest, even though the manifest is cheaper and more visibly useful.
Three reasons:

1. **Every later phase is a "which candidate won and why" problem** — resolver
   scores, element grounding, verify verdicts, rejected plan steps. Phase 0 is
   the only phase that makes those answerable. Build it second and Phase 1 gets
   debugged blind, then re-debugged once the trace exists.
2. **It is the one phase the GPU contention cannot block.** The operator's eval
   owns the GPU. Phase 3.2's bake-off is explicitly blocked on it; Phase 1
   wants `appindex`/drive scans and STT work that is happier on a quiet machine.
   Phase 0 is pure plumbing over existing call sites.
3. **It forces the protected-file conversation early, at its smallest.**
   H5-H7 + H14 are ~21 additive lines with no control-flow change. Getting that
   sign-off now, on the smallest possible diff, de-risks Phase 6's ~84-line
   `brain/agent.py` harvest later — instead of discovering the authorization
   question four phases deep with a large diff attached.

**Suggested dispatch scope, explicitly bounded:**

> Build `dispatch/dtrace.py` (turn-scoped decision trace → `vault/traces/decisions.jsonl`,
> reusing `dispatch/trace.py`'s daemon-queue writer), wire hooks H1-H4 and
> H8-H13 from `TRACE_COVERAGE.md` §4, add the structured-payload sidecar at the
> `tools/registry.run` chokepoint, and ship `training/trace_review.py`
> (`--last N` / `--turn ID` / `--lane` / `--failed` / `--slow`). Additive only:
> `smartlane.jsonl`, `planner.jsonl` and `dispatch_log/` keep their current
> behaviour. **Do not touch `brain/`, `killswitch.py` or `supervisor.py`** —
> land H5-H7 and H14 as a separate, clearly-marked patch for sign-off, and ship
> v1 with those four fields as `null` if the sign-off has not arrived.
> `route.considered` is optional; `matcher` is not.

Fold in the three config debts (duplicate `OLLAMA_MODEL`, the two split
defaults) while building the config fingerprint — they are in the file already.
