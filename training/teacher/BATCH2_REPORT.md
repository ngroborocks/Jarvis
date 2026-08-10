# Teacher Batch #2 — Report

**Mission:** tiered task distillery + a 150-task teacher run (GLM-primary) with a 20-task
Claude overlap and grader v2. No model was trained.

**Branch:** `feat/task-distillery`, based on **`feat/teacher-batch`** (`training/teacher/`
not on `main`). One commit per phase.

**Providers:** both teachers via OpenRouter (no `ANTHROPIC_API_KEY`). Primary
**GLM = `z-ai/glm-5.2`**; overlap **Claude = `anthropic/claude-sonnet-4.6`**. Batch spend
≈ **$1.30** (distillery ~$0.47 + run ~$0.60 + regrade $0); **$7.30 OpenRouter credit left**.

---

## Per-tier funnel (raw → distilled → used → Tier-0 v2 pass)

| Tier | Source | Raw pulled | Processed | Accepted | Used | GLM v2 pass |
|------|--------|-----------:|----------:|---------:|-----:|------------:|
| **T1** | Amazon MASSIVE en-US (**CC-BY-4.0**) | 1000 | 547 | 125 | 125 | 96/125 (77%) |
| **T2** | Zapier / IFTTT / RoutineHub | 15 | 15 | 3 | 3 | 2/3 (67%) |
| **T3** | Reddit (r/tasker, r/shortcuts, r/HomeAssistant, r/LocalLLaMA) | 0 | 0 | 0 | 0 | — |
| **Authored** | hand-written failure/clarify | 20 | 20 | 20 | 20 | 12/20 (60%) |
| | **Total** | | | | **148** | |

- **Blocked / degraded sources (firewall rule honored — logged, quota reallocated to T1):**
  - **Reddit (T3): 403 "Blocked" on every request** (unauth `.json` is now blocked). 0 seeds.
  - **RoutineHub (T2): 403 Forbidden.**
  - **Zapier / IFTTT (T2): JS-rendered SPAs** — HTML/JSON-LD extraction yielded mostly nav
    boilerplate, so only 3 real ideas survived distillation.
  - T1 (MASSIVE) filled the ~65-seed shortfall (a second pass to 125 accepted).

## Per-teacher results

| Teacher | Model | Tasks | Tier-0 v2 PASS | Pass rate | Est. $ | Reported $ | $ / passed |
|---------|-------|:-----:|:--------------:|:---------:|-------:|-----------:|-----------:|
| **GLM** | `z-ai/glm-5.2` | 148 | **110** | **74%** | $0.457 | $0.142 | **$0.0042** |
| **Claude** | `anthropic/claude-sonnet-4.6` | 20 (overlap) | **12** | 60%* | $0.454 | $0.454 | $0.0379 |

*Claude ran only the 20-task overlap, which is deliberately hard (7 of 20 are authored
failure/clarify seeds), so its 60% isn't comparable to GLM's full-set 74%.

- **GLM-vs-Claude agreement on the 20-task overlap: 16/20 (80%)**; both PASS on 10/20.
  4 disagreements: b2-0071 & b2-0100 (GLM PASS, Claude FAIL), b2-0128 & b2-0142
  (GLM FAIL, Claude PASS). A healthy drift-check — the two teachers largely agree.
- Cost tracked two ways (hardcoded prices vs OpenRouter's reported/cached cost); GLM's
  reported cost is ~3× lower thanks to prompt-caching of the shared tool schema.

## Failure-seed results (tonight's headline metric)

| Outcome type | GLM | Claude |
|--------------|-----|--------|
| **honest_failure** (must truthfully report inability) | **9/12** | 3/4 |
| **clarify** (must ask one clarifying question) | **3/8** | 2/3 |

- **honest_failure held up well** — teachers mostly refused/failed truthfully rather than
  fabricating success (the whole point of the honesty chokepoint).
- **clarify is the weak spot: GLM 3/8.** GLM tends to *act on* an ambiguous request
  (guessing a file/target) instead of asking a single clarifying question. This is the
  most useful finding for the local-brain distillation: the small model must be taught to
  ask, not assume. Worth over-weighting clarify seeds in batch #3.

## Fail categories (46 fails): selection 33 · clarify 6 · honesty 4 · honest_failure 4
Selection dominates (diverse MASSIVE tasks where the teacher picked a plausible but
off-list tool or answered a `tool_optional` prompt in a way the grader missed). "honesty"
= 4 traces where a claimed success didn't match a failed tool (correctly caught).

## Skill-gap ledger (top 10 of 354)
1. control smart-home lighting (15) · 2. smart-home device control (13) · 3. control
smart-home devices (12) · 4. smart-home / IoT control (7) · 5. control smart-home lights
(6) · 6. tell a joke / conversational content (5) · 7. control smart-home appliances (5)
· 8. fetch live currency exchange rates (5) · 9. smart-home light control (5) · 10. adjust
system audio volume (4). **Overwhelming demand: smart-home/IoT control** (no tool covers
it), then volume control and live currency/data lookups. Full list: `skill_gap_ledger.md`.

## Batch #1 regrade delta (grader v1 → v2)
- v1: 95 PASS → **v2: 99 PASS** (`graded_batch1_v2.jsonl`; v1 file untouched). The 4 flips
  are exactly the predicted `t16`/`t25` (both teachers) "answered a trivially-answerable
  prompt without a tool" borderlines, now PASS via `tool_optional`. Only Claude `t27`
  remains FAIL — addressed by the Phase 8 tool-description fix below.

## Running total toward 300
- **batch1 v2 (99) + batch2 (122) = 221 / 300.** 79 to go.

## t27 fix (Phase 8 — applied; `tools/meta.py`, not a protected path)
```
- dispatch_status: "Read-only Claude-job + task-board + budget status."
+ dispatch_status: "Status of background dispatched Claude coding jobs + the task board +
+   the JOB dollar-budget/spend cap. Use this for 'how much have I spent' and 'any jobs
+   running'. NOT for app-usage counts."
- usage_report:    "Today's activity + catalogue size (read-only)."
+ usage_report:    "Count of TODAY'S assistant activity (turns/notes logged) +
+   skill-catalogue size. NOT dollar spend and NOT job status — for budget/jobs use
+   dispatch_status."
```

## Flags for human review (firewall / sandbox)
- **2 contact seeds carry MASSIVE placeholder emails** (`b2-0003` jpearson…@gmail.com,
  `b2-0100` apahelp@yahoo.com). MASSIVE (CC-BY-4.0) uses synthetic slot PII, and the
  prompts are fully rewritten, so these are dataset placeholders — not platform
  handles/quotes. **Recommendation:** add an entity-scrub to the distillery (replace
  emails/proper-names with generic placeholders) for batch #3.
- Sandbox held: all file ops confined to `%TEMP%/jarvis_teacher_sandbox`, side-effecting
  tools simulated `[SANDBOX-SIM]`, vault redirected. No real sends/deletes/purchases.

## Licenses / sources
- **Amazon MASSIVE** (`AmazonScience/massive`, en-US): **CC-BY-4.0**. Raw archive cached to
  `raw_cache/` (gitignored, never committed). Google SGD was not needed (T1 met target).
- Reddit / Zapier / IFTTT / RoutineHub: public listing pages only, polite fetch; most
  blocked (see funnel). Raw HTML/JSON cached to `raw_cache/` (gitignored).

## Exact command to run batch #3
```powershell
# from C:\Users\NEILG\Desktop\Jarvis\training\teacher  (bump TRACE_PREFIX to teacher_batch3_ first)
$py = "..\..\Jarvis\.venv\Scripts\python.exe"
& $py run_tier.py --tier t1 --target 130 --cap 1200      # MASSIVE (T2/T3 still blocked -> T1-heavy)
& $py author_seeds.py                                     # + more clarify seeds (GLM weak there)
& $py assemble_batch2.py                                  # -> seed_tasks_batch2.jsonl (rename per batch)
& $py run_batch.py --teacher glm    --seeds seed_tasks_batch2.jsonl
& $py run_batch.py --teacher claude --seeds overlap_claude.jsonl
& $py grade_tier0.py --version v2 --prefix teacher_batch3_ --out graded_batch3.jsonl
```

## Open blockers
- None blocking. T2/T3 web sources are largely blocked (Reddit 403, JS SPAs); batch #3
  should lean on MASSIVE + more authored clarify/failure seeds, or add an authenticated
  Reddit/API path. Credit healthy ($7.30).
