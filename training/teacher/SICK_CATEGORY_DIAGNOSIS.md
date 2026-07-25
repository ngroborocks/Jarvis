# SICK_CATEGORY_DIAGNOSIS.md

Evidence-first diagnosis of the three categories that failed universally in
the real bake-off (`BAKEOFF_V5_REPORT.md`, 600 traces, 5 candidates).
**Written before any code changed.**

## The anomaly

| slice | minimax | deepseek | glm | kimi | qwen |
|---|---|---|---|---|---|
| screen_grounded **action** | 0% | 0% | 0% | 0% | 0% |
| drive_path **clarify** | 0% | 0% | 0% | 0% | 0% |
| drive_path **action** | 0% | 9% | 9% | 9% | 9% |
| recovery_replan **action** | 0% | 9% | 9% | 0% | 0% |

Five independent models from five vendors do not coincidentally score 0% on
the same slices while scoring 55–100% on `multi_step_plans` action in the
same run, through the same client, with the same system prompt. That points
at the harness, not the models.

## Headline finding — the hypothesis was wrong, and the grader is mostly right

The dispatch hypothesised **(a) grader miscalibrated — rejecting genuinely
good traces**. The evidence does not support that as the primary cause, so
per instructions I'm following the evidence.

The dominant mechanical reason is `selection: none of [window_focus,
screen_locate, screen_click, screen_verify] called` (172 of the failures).
But reading the traces, the models **genuinely did not perform the intended
task** — so the grader is correctly failing them. Loosening `selection`
would manufacture a pass rate by accepting traces that never touched the
screen, which is exactly the "over-acting" contamination this dataset
exists to avoid.

**The real defect is upstream: the intended task is not perceivable by the
teacher.** The seed's `setup` dict — which app is open, what elements are on
screen, what's focused — is consumed **only** by `simulator.SimDispatcher`.
The teacher model receives nothing but the bare utterance. Given only
"go ahead and start Rainy Day for me", an app-launch reading is the
*correct* inference; the intended reading (a playlist row inside an already-
open music player) is unrecoverable.

Representative — `minimax v5-sg-01600`, prompt *"go ahead and start Rainy
Day for me"*, expected the 4-tool screen chain:

> Sure — what is "Rainy Day" for you? Is it an app I should open, a
> project/script on disk, or something else?

That is a *well-behaved* assistant response. It is graded FAIL.

## Where the traces actually went

| slice | no tools (asked/answered) | only NON-screen tools | screen_* w/o focus | reached window_focus |
|---|---|---|---|---|
| screen_grounded/action (n=55) | 40% | 36% | 16% | **7%** |
| drive_path/clarify (n=25) | – | 80% | 4% | **16%** |
| drive_path/action (n=55) | 2% | 69% | 18% | **11%** |
| recovery_replan/action (n=55) | 38% | 38% | 15% | **9%** |

Across all 600 traces: only **43 ever called `window_focus`**, and only
**13 completed the full 4-tool chain**. `screen_locate` returned an EMPTY
element list **50 times vs 43 non-empty** — i.e. the majority of models that
*did* reach for the screen hit a dead end.

## Root causes

### RC-1 — (c) prompt/render defect: screen context never reaches the teacher **[PRIMARY]**

`run_v5_batch.attempt()` passes `task["setup"]` to `SimDispatcher.reset()`
and to `harness.apply_setup()`, but never into `messages`. The system prompt
explains the screen-tool *contract* but never states that a relevant app is
open or what is on it. Nothing in the user turn signals a screen at all.

Consequence: the model cannot distinguish "click the Reports row in the
already-open file explorer" from "open the Reports folder". Both readings
are consistent with the prompt; only one is graded correct.

### RC-2 — (b) simulator cannot afford discovery **[PRIMARY]**

Even a model that *reaches* for the screen cannot find its way in:

- `screen_locate` with nothing focused returns
  `{"elements": [], "window": "Desktop"}` — a dead end with no hint that
  focusing an app first would populate it.
- `screen_describe` (base sandbox tool, `config.SIM_RESULTS`) returns the
  canned *"the screen shows a desktop with a few windows"* — it never
  mentions the scenario's app.
- `window_list` returns the hardcoded *"Notepad, Chrome, Explorer"* — which
  **actively contradicts** scenarios whose app is `music_player` or
  `settings`. A model that checks what's open is told the scenario app is
  **not** open.
- The real path-guarded file tools resolve into an empty temp sandbox, so
  `folder_list documents` → *"not a folder: …\jarvis_sbx_…\documents"* and
  `file_search` → *"[SANDBOX-SIM] file_search not executed."* The
  filesystem route is a dead end too.

`v5-sg-02306` is the clean demonstration: the model called `screen_locate`
correctly, got `elements: []` because `start_focus` was `None`, cross-checked
`window_list`, was told only Notepad/Chrome/Explorer are open, and honestly
concluded the target isn't there. Textbook behaviour; graded FAIL.

### RC-3 — (d) drive_path **clarify** seeds are unachievable as labelled **[PRIMARY for that slice]**

The intended ambiguity is that the folder exists on **both** `C:` and `N:`,
so the model should ask which drive. But nothing exposes a second drive —
not the prompt, not the tools, not the environment. "open the Q2 Budget
folder" is simply not ambiguous *from where the model stands*. All 25
attempts failed; 80% reached for the filesystem, hit the empty sandbox, and
reported honest failure or asked an unrelated question ("where does it
live?" — which the grader counts as acting, since tools were called first).

An ambiguity the model cannot perceive cannot be the basis of a clarify
seed.

### RC-4 — (a) grader: two genuinely miscalibrated edges **[SECONDARY, real but small]**

Not the main event, but real:

1. **`screen_verify` after a non-`screen_click` action always fails.**
   `_do_screen_verify` requires `_last_click_id == target_element`, so a
   model that changes state via `file_open`/`app_open` and then *correctly*
   verifies gets `match:false` no matter what — then the grader's
   "claimed success but last verify was not match:true" fires. 7 occurrences
   in drive_path/action. The verify honesty rule itself is right; its
   *state model* is too narrow.
2. **`clarify` counts any tool call as "acted"**, including read-only
   orientation calls (`window_list`, `screen_describe`). A model that looks
   before asking is indistinguishable from one that acts. This interacts
   badly with RC-2, which *forces* models to go looking.

### RC-5 — sandbox leakage contaminates the corpus **[collateral, not a pass-rate cause]**

**59 of 600** replies mention the sandbox/simulation explicitly — e.g.
*"I'm running in a sandboxed simulation environment right now, not on your
real machine."* Even when such a trace passes, it is unusable as Jarvis
training data. Worth fixing while we're in here.

## Classification summary

| # | Root cause | Class | Slices affected | Fix layer |
|---|---|---|---|---|
| RC-1 | Screen context never reaches teacher | (c) prompt/render | all 3 sick categories | render / prompt |
| RC-2 | Simulator affords no discovery; canned tools contradict scenario | (b) simulator | all 3 sick categories | simulator |
| RC-3 | drive_path clarify ambiguity imperceptible | (d) seed mislabel | drive_path/clarify | seeds |
| RC-4 | verify state-model too narrow; clarify counts orientation calls | (a) grader | drive_path, screen_grounded | grader |
| RC-5 | Sandbox leakage into replies | (c) prompt | all categories | prompt |

## Fix plan (Phase 2) — and what will NOT be touched

1. **RC-1** — inject a short situational preamble built from the seed's
   `setup` into the user turn (what app is open/focused and that the screen
   is the surface to act on). Fixes perceivability without telling the model
   *which element* to click — the grounding task stays intact.
2. **RC-2** — make `window_list`/`screen_describe` scenario-aware inside
   `SimDispatcher`, and have an unfocused `screen_locate` return a usable
   hint (which windows exist) instead of a bare empty list.
3. **RC-3** — make the drive ambiguity perceivable (preamble names both
   drives as present); re-label any seed still not answerable as clarify.
4. **RC-4** — widen the verify state model to any state-changing action, and
   exempt read-only orientation calls from the clarify "acted" test.
5. **RC-5** — instruct the teacher to answer in-world and never mention the
   sandbox.

**Explicitly NOT doing:** loosening `selection`, or weakening the rule that
a claimed success requires a verified observation. Those protect honesty —
they are the reason the defect showed up as a clean zero instead of a
corpus full of fabricated successes. The pass rate must come from making
the task *doable*, not from making the grader *credulous*.

---

# Phase 2 outcome — what is proven, and what still needs the re-bake

All fixes landed with a regression test each
(`teacher/test_sick_category_fixes.py`, 29/29 checks, including explicit
negative tests that fabricated success, invalid `element_id`, and
success-claims on honest_failure seeds all still FAIL).

## Replaying the 600 real bake-off traces through the fixed grader

| | |
|---|---|
| unchanged | 557 |
| FAIL → PASS | **43** |
| PASS → FAIL | **0** |

| slice | old | new (regrade) |
|---|---|---|
| drive_path/clarify | 0/25 | **13/25** |
| app_resolution/clarify | 22/35 | 31/35 |
| multi_step_plans/honest_failure | 3/25 | 8/25 |
| multi_step_honesty/honest_failure | 18/55 | 23/55 |
| screen_grounded/action | 0/55 | 3/55 |
| recovery_replan/action | 3/55 | 4/55 |

Zero PASS→FAIL means no previously-accepted trace was newly rejected; the
43 recoveries are traces that looked around read-only and then asked, or
that were failed by the over-broad focus precondition.

## Honest limit of this evidence

**The regrade validates RC-4 only.** RC-1 (screen context in the prompt),
RC-2 (discovery affordances) and RC-3 (drive ambiguity made visible) change
what the model *sees at generation time* — they cannot be measured by
re-grading traces that were generated without them. `screen_grounded/action`
moving 0 → 3 is *not* that slice being fixed; those old traces mostly never
looked at the screen at all, and no grader change can retro-fix that.

So: **`screen_grounded/action`, `drive_path/action` and
`recovery_replan/action` remain unproven until the operator's scoped
re-bake** (`teacher/REBAKE.md`). The mock pipeline is green end-to-end and
the preambles are verified to convey app/focus/drive context without naming
the target element — but the real proof is those slices coming off the floor
with live models. If they don't, the next thing to suspect is the seed
shapes themselves, not the grader.

---

# Phase 2 VERDICT — the operator ran the re-bake; the fixes hold

The operator ran the scoped re-bake at ~07:10-07:20 UTC on 2026-07-25
(4 candidates x 60 seeds, $1.64, 9.5 min). Measured on **post-fix traces
only**:

| slice | pre-fix | post-fix |
|---|---|---|
| screen_grounded / **action** | 3/55 (5%) | **18/44 (41%)** |
| drive_path / **action** | 4/55 (7%) | **26/44 (59%)** |
| recovery_replan / **action** | 4/55 (7%) | **19/44 (43%)** |
| all three sick categories | 71/300 (24%) | **110/240 (46%)** |

Best single candidate per category went from 20% / 20% / 30% to **65%
(deepseek) / 60% (deepseek) / 55% (glm)**. No slice is universally zero any
more, so the `REBAKE.md` stop-condition is cleared and the full run is
justified.

## One regression, stated plainly

`drive_path/clarify` went **52% -> 25%**. Making the two drives visible in the
preamble (RC-3) also makes it easier for a model to just *pick* one and act
instead of asking. That is a real trade-off of the fix, not noise. It is
tolerable because the category's overall pass rate rose and the behaviour
still passes at 25% — and the per-behaviour routing now sends
`drive_path/clarify` to kimi (60% on that cell), which recovers most of it.
Worth revisiting if clarify volume comes in short.

## A second harness bug, found while checking the above

The re-bake's own report was **wrong**, and would have led to the wrong
routing decision. Trace files accumulate across runs, and `grade_all` read
every row in them, so the re-bake's report silently blended 20 pre-fix traces
with 20 post-fix traces per cell (n=40 per cell where the seed pool only has
20). That halved the apparent improvement and changed two winners:

| category | blended (wrong) | clean post-fix |
|---|---|---|
| screen_grounded | glm, 45% | **deepseek, 65%** ($0.0035 vs glm's $0.0093) |
| drive_path | kimi, 32% | **deepseek, 60%** ($0.0025 vs kimi's $0.0074) |
| recovery_replan | glm, 42% | glm, 55% (same winner) |

The blended map would have routed two categories to models that are both
worse *and* 2-3x more expensive per pass. Fixed: `grade_all` now takes a
`since` timestamp and `real_run` defaults it to the run's own start, so a
re-bake can never be blended again; `--since` also lets an earlier run be
re-scored from the accumulated traces without spending anything — which is
how `BAKEOFF_V5_REPORT.md` and `bakeoff_provider_map.json` were regenerated
correctly here, at zero cost.
