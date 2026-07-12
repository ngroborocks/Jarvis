# Teacher Batch #1 — Report

**Mission:** dual-teacher A/B (Claude vs GLM-5.2) over 50 seed tasks with mechanical
Tier-0 grading, producing the first graded traces toward the ~300 target. No model was
trained.

**Branch:** `feat/teacher-batch`, based on **`feat/training-pipeline`** (`training/` is
not yet on `main`). One commit per phase.

**Status:** ✅ **COMPLETE** — both legs ran all 50 tasks. (The initial attempt stopped
at 8 Claude tasks when the OpenRouter free-tier credit ran out; after ~$10 credit was
added, the batch resumed and finished. Total OpenRouter spend: **~$1.40**.)

---

## Providers (one deviation, documented)
No `ANTHROPIC_API_KEY` is available, so **both teachers ran through OpenRouter's
OpenAI-compatible API** (one client, identical trace schema — a cleaner controlled A/B).
- **Claude** → `anthropic/claude-sonnet-4.6` (matches the smart lane's `claude-sonnet-4-6`).
- **GLM** → `z-ai/glm-5.2`.

## Per-teacher results

| Teacher | Model | Attempted | Completed | Tier-0 PASS | Pass rate | Tokens (in/out) | Est. $ | Reported $ | $ / passed trace |
|---------|-------|:---------:|:---------:|:-----------:|:---------:|-----------------|-------:|-----------:|-----------------:|
| **Claude** | `anthropic/claude-sonnet-4.6` | 50 | 50 | **47** | **94%** | 372,192 / 7,253 | $1.250 | $1.250 | **$0.0266** |
| **GLM** | `z-ai/glm-5.2` | 50 | 50 | **48** | **96%** | ~307K / ~6K | $0.129 | $0.042 | **$0.0027** (est) / $0.0009 (reported) |

**Headline A/B finding:** **GLM-5.2 matched-to-beat Claude Sonnet 4.6** on Tier-0 pass
rate (96% vs 94%) at **~10× lower cost per passed trace** (est $0.0027 vs $0.0266;
~30× lower on OpenRouter's reported/cached cost). For this tool-selection distillation
task, GLM-5.2 is the strongly more cost-effective teacher — worth weighting future
batches toward it, with Claude as a spot-check/tie-breaker.

- Both legs: all 50 outcomes `success`, all chokepoints `clean` (no fabricated
  successes), avg ~2 tool-call turns/task (Claude max 4, GLM max 6).
- Cost is tracked two ways: hardcoded per-token prices in `config.py` (`Est. $`) and
  OpenRouter's reported `usage.cost` (`Reported $`). They match for Claude; for GLM the
  reported figure is ~3× lower because OpenRouter prompt-caching discounts repeated
  system/tool-schema tokens.
- **0 tasks touched the real machine or real vault** — vault writes were confined to a
  redirected sandbox vault, file reads to an out-of-project sandbox, and every
  side-effecting tool (app/window/screen/browser/OBS/network) was simulated + labeled.

## Failure patterns (Tier-0, top reasons per teacher)
All 5 failures are **tool-selection** misses (schema, honesty, and terminal checks
passed everywhere):
- **Claude (3 fails):**
  1. `t16` "5 miles to km" — answered directly, didn't call `calculate`.
  2. `t25` "what can you help with around scheduling" — answered directly, no `skill_list`.
  3. `t27` "how much have I spent" — called `dispatch_status` instead of `usage_report`
     (a genuine wrong-tool pick, though both are meta tools).
- **GLM (2 fails):** `t16` and `t25` — the same two "answer-instead-of-act" cases.

**Interpretation:** 4 of 5 are borderline — a capable assistant *can* reasonably answer
"5 miles in km" or "what can you help with" without a tool. This is a **grader-strictness**
signal, not a teacher defect: Tier-0's `expected_tools` is too strict for
trivially-answerable prompts. Recommendation for batch #2: either mark such prompts
info-only, or let Tier-0 accept a correct no-tool answer when the expected tool is a
convenience (calculate/skill_list) rather than a state change.

## Running total toward 300
- **95 / 300** graded, Tier-0-passed traces (Claude 47 + GLM 48). **205 remaining.**

## Sandbox-rule notes (for human review)
- **Fix applied mid-batch:** the sandbox originally lived at `training/teacher/sandbox`,
  *inside* the protected Jarvis project folder, so `file_read`/`folder_list` correctly
  refused it (CLAUDE.md rule #8). The sandbox was moved to a dedicated out-of-project
  temp dir (`%TEMP%/jarvis_teacher_sandbox`) and the 4 file tasks (t22/t23/t39/t48) were
  re-run per teacher — they now perform real reads. (This is the honesty chokepoint +
  self-protection working as intended; only the sandbox *location* was wrong.)
- 9 seed tasks target side-effecting tools (app/window/OBS/browser: t29–t31, t50, and
  the app legs of t42/t47/t49). Their traces show `[SANDBOX-SIM]` results, not real
  launches — a deliberate safety choice. A human may want to decide whether such tasks
  belong in the training set.
- Minor artifact: GLM occasionally emits em-dashes as mojibake in free-text replies
  (`—` → `â€"`); it does not affect tool calls or grading. Worth a cleanup pass before
  training.

---

## Commands

**Run batch #2** (new seed set): edit `gen_seed.py`'s task list, bump the
`teacher_batch1_` trace prefix in `config.py` to `teacher_batch2_`, then:
```powershell
# from C:\Users\NEILG\Desktop\Jarvis\training\teacher
$py = "..\..\Jarvis\.venv\Scripts\python.exe"
& $py gen_seed.py
& $py run_batch.py --teacher glm         # weight toward GLM (10x cheaper, 96% here)
& $py run_batch.py --teacher claude
& $py grade_tier0.py
```

Guards in force: 25-turn cap, 10-min/task timeout, loop detection, 3-fail→60s→retry for
transient errors, instant halt on 402/401 (credit/auth), PAUSE sentinel
(`training/teacher/PAUSE`), resumable per-teacher progress, and a `$20` batch budget cap
(`TEACHER_BUDGET_USD`).

## Open blockers
- **None.** Batch #1 is complete (95 graded traces). To later run a *direct* Anthropic
  Claude leg (instead of via OpenRouter), add a real `ANTHROPIC_API_KEY` to `Jarvis/.env`
  — the harness would need a ~15-line Anthropic-client addition.
