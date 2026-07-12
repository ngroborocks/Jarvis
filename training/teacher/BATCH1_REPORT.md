# Teacher Batch #1 — Report

**Mission:** dual-teacher A/B (Claude vs GLM-5.2) over 50 seed tasks with mechanical
Tier-0 grading, producing the first graded traces toward the ~300 target. No model was
trained.

**Branch:** `feat/teacher-batch`, based on **`feat/training-pipeline`** (`training/` is
not yet on `main`). One commit per phase.

---

## ⚠️ Outcome: PARTIAL — blocked on OpenRouter credit

Both teachers were routed through OpenRouter because **no `ANTHROPIC_API_KEY` is
available** (blank in `Jarvis/.env` and not in the environment). The provided
OpenRouter key belongs to a **free-tier account with `total_credits: 0`**. The
free allowance (~$0.21) was consumed by the first 8 Claude tasks, after which every
call returns **HTTP 402 Payment Required**. The GLM leg 402s on its first task.

- **Claude leg:** 8 / 50 tasks completed before the credit ran out.
- **GLM leg:** 0 / 50 — blocked immediately (same account, no credit).
- This is an external blocker; no key was fabricated and no credit was added.

The harness is fully built, validated, and **resumable**: add credit to the OpenRouter
account and re-run (commands below) to finish both legs — the 8 completed Claude tasks
are skipped automatically.

---

## Per-teacher results

| Teacher | Model | Attempted | Completed | Tier-0 PASS | Pass rate | Tokens (in/out) | Est. $ | Reported $ | $ / passed trace |
|---------|-------|:---------:|:---------:|:-----------:|:---------:|-----------------|-------:|-----------:|-----------------:|
| **Claude** | `anthropic/claude-sonnet-4.6` | 8 | 8 | **8** | **100%** | 66,022 / 737 | $0.2091 | $0.2091 | **$0.0261** |
| **GLM** | `z-ai/glm-5.2` | 0 | 0 | 0 | n/a | 0 / 0 | $0.00 | $0.00 | n/a |

- Claude leg: avg 2.2 tool-call turns/task (max 4), all 8 outcomes `success`, **0
  simulated tool calls** (t01–t08 all used real sandbox vault tools — notes, tasks,
  reminders, journal — written to `training/teacher/sandbox/vault/`, never the real vault).
- Cost is tracked two ways: the hardcoded per-token prices in `config.py`
  (`Est. $`) and OpenRouter's reported `usage.cost` (`Reported $`). They match for
  Claude here; for GLM they diverge (~3×) because OpenRouter prompt-caching discounts
  the reported cost — noted for when the GLM leg runs.
- **No A/B comparison is possible yet** — the GLM leg never ran. That is the headline
  gap to close once credit is available.

## Failure patterns (top 3 per teacher)
- **Claude:** none — all 8 attempted tasks passed Tier-0 (schema-valid tool calls, a
  called tool in `expected_tools`, clean honesty chokepoint, terminal answer, no loops).
- **GLM:** n/a (leg did not run).

## Running total toward 300
- **8 / 300** graded, Tier-0-passed traces (all Claude). 292 remaining; the immediate
  next step (finishing this batch after credit is added) yields up to 42 more Claude +
  50 GLM = 92 more toward the target.

## Sandbox-rule ambiguities (flagged for human review)
- None among the 8 completed tasks — all were sandbox-confined vault writes.
- For when the batch resumes: 9 seed tasks target side-effecting tools
  (app/window/OBS/browser: t29, t30, t31, t39-partial, t47-partial, t50, and the app
  legs of t42/t49). The dispatcher **simulates** these (labeled `[SANDBOX-SIM]`), so
  their traces will show simulated tool results rather than real launches. This is a
  deliberate safety choice; a human may want to decide whether such tasks belong in the
  training set or should be replaced with fully-real safe tasks in batch #2.
- Minor artifact: GLM emits em-dashes as mojibake in free-text replies (`—` → `â€"`).
  It does not affect tool calls or grading; worth a cleanup pass before training. (Did
  not occur in the 8 Claude traces.)

---

## Commands

**Resume and finish THIS batch** (after adding credit at https://openrouter.ai/credits):
```powershell
# from C:\Users\NEILG\Desktop\Jarvis\training\teacher
$py = "..\..\Jarvis\.venv\Scripts\python.exe"
& $py run_batch.py --teacher claude      # resumes t09-t50 (t01-t08 skipped)
& $py run_batch.py --teacher glm         # all 50 (fresh)
& $py grade_tier0.py                     # re-grade every trace
```

**Run batch #2** (new seed set, after batch #1 completes): edit `gen_seed.py`'s task
list (or add a batch id) and change the `teacher_batch1_` trace prefix in `config.py`
to `teacher_batch2_`, then:
```powershell
& $py gen_seed.py                        # regenerate seed_tasks.jsonl
& $py run_batch.py --teacher claude
& $py run_batch.py --teacher glm
& $py grade_tier0.py
```

Guards in force: 25-turn cap, 10-min/task timeout, loop detection, 3-fail→60s→retry for
transient errors, instant halt on 402/401 (credit/auth), PAUSE sentinel
(`training/teacher/PAUSE`), and a `$20` batch budget cap (`TEACHER_BUDGET_USD`).

## Open blockers
1. **OpenRouter account has $0 credit** — the single blocker. Add credit to run the
   remaining 42 Claude + 50 GLM tasks. (Or set a real `ANTHROPIC_API_KEY` for a direct
   Claude leg — the harness would need a ~15-line Anthropic-client addition.)
