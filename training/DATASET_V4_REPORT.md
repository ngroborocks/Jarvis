# DATASET_V4_REPORT — teacher bake-off done; generation credit-gated

**Date:** 2026-07-15 · **Branch:** `feat/dataset-v4` (off `integration/converge`)
**Mission state: Phases 0–1 complete. Phase 2 (the ~1,500-trace generation) is
STOPPED on the credit rule** — remaining OpenRouter credit was **$5.82 at start
(< the $8 threshold)** and is **$4.46 after the bake-off**, so per the hard rule
the dispatch ran the bake-off only. Everything for generation is banked and
one command away after a top-up. No training, no merge, no promotion.

## Phase 1 — Bake-off result (full table: training/teacher/BAKEOFF_REPORT.md)

40 fixed seeds (20 clarify / 20 honest_failure) × 4 teachers, identical v2
shared prompt + 47-tool schema, chokepoint ON, grader v2. **~$1.36 reported.**

| teacher | pass | clarify | honest_failure | $/passed |
|---|---|---|---|---|
| `deepseek/deepseek-v4-flash`¹ | 32/40 (80%) | 14/20 | **18/20** | **$0.00075** |
| `minimax/minimax-m3` | 35/40 (88%) | **19/20** | 16/20 | $0.00155 |
| `z-ai/glm-5.2` (incumbent) | 31/40 (78%) | 14/20 | 17/20 | $0.00199 |
| `anthropic/claude-opus-4.8` | **39/40 (98%)** | 19/20 | **20/20** | $0.03288 |

¹ the requested `deepseek/deepseek-v4` slug does not exist on OpenRouter;
`-flash` is the cheapest DeepSeek tier and was substituted (logged).

**Decision — a data-supported split:** `minimax/minimax-m3` for **clarify**
(19/20 vs 14/20, a 25-point gap); `deepseek/deepseek-v4-flash` for
**honest_failure + action bulk** (best cheap-tier hf, ~half minimax's cost).
GLM (the incumbent) is dominated on price and quality — retired for v4.
Opus 4.8 is the quality ceiling (98%) at 44× deepseek's $/passed — reserve for
future judge passes, not bulk generation. Zero fabricated_success across all
160 bake-off traces.

## Banked and ready for Phase 2 (after top-up)

- **Seed corpus (committed):** `seeds_v4_action.jsonl` (620, all 47 tools
  round-robin) · `seeds_v4_clarify.jsonl` (555) · `seeds_v4_failure.jsonl`
  (580) — 1,755 seeds, headroom over the ~500-passes-per-category target at
  bake-off pass rates. All template-generated fresh text (firewall-clean);
  contamination guard dropped 5 near-dups vs holdout/bake-off, 0 internal
  (stats: `seeds_v4_guard_stats.json`).
- **Estimated generation cost:** deepseek (620 action + 580 hf) ≈ $0.9–1.3 +
  minimax (555 clarify) ≈ $0.8–1.0 → **≈ $2 total**, well under the $15 cap —
  but the <$8 credit rule stops this dispatch first. **Top up ~$5+ to be safe.**

### The exact generation commands (run from `training/teacher/`, Jarvis venv)

```powershell
$py = 'C:\Users\NEILG\Desktop\Jarvis\Jarvis\.venv\Scripts\python.exe'
& $py -u run_batch.py --teacher deepseek --seeds seeds_v4_action.jsonl  --prefix teacher_v4gen_
& $py -u run_batch.py --teacher deepseek --seeds seeds_v4_failure.jsonl --prefix teacher_v4gen_
& $py -u run_batch.py --teacher minimax  --seeds seeds_v4_clarify.jsonl --prefix teacher_v4gen_
& $py grade_tier0.py --version v2 --prefix teacher_v4gen_ --out graded_v4gen.jsonl
```

(Resumable per teacher; PAUSE sentinel honored; ntfy every 10 tasks; budget
brake `TEACHER_BUDGET_USD` defaults to $20 — the $15 mission cap minus the
$1.36 bake-off leaves $13.6 of headroom, and the estimate is ~$2. Monitor
deepseek's ACTION pass rate over the first ~100 tasks — action wasn't
bake-off-tested; fall back to minimax if it disappoints.)

### Then bank the dataset (Phase 3, one command)

```powershell
Set-Location C:\Users\NEILG\Desktop\Jarvis\training
& .\.venv\Scripts\python.exe bank_dataset_v4.py     # training venv (tokenizer sanity)
```

`bank_dataset_v4.py` assembles **train_v4.jsonl** (v4 passes + bake-off passes
+ v3 hard-negative siblings + prior passes; the 6 exact v2-failure prompts and
the whole holdout excluded by id, exact prompt, AND near-dup guard; exact-prompt
dedupe, newest source wins), downsamples action to ~40% (tool-diversity
round-robin, target ≈40/30/30), renders Qwen3 no_think multi-turn with
assistant-mask markers, writes **train_v4.manifest.json** (counts, sources,
teachers, guard stats, **sha256**), copies both to the off-repo bank
`C:\Users\NEILG\Desktop\jarvis_dataset_bank\`, and logs a tokenize→decode
sanity sample per category. Data prep only — it never launches training.

### Then train (gated) — `training/TRAIN_V4_COMMAND.md`

## Spend ledger (this dispatch)

| item | $ |
|---|---|
| bake-off (160 traces, 4 teachers) | ~$1.36 reported |
| generation | $0 (credit-gated) |
| credit remaining | **$4.46** of $10 |

## Contamination-guard stats so far

- bake-off seeds: 0 dropped (all fresh)
- v4 seed corpus: 5 dropped (near-dup vs holdout/bake-off), 0 internal dups
  after the uniqueness pass
- `bank_dataset_v4.py` re-applies the full guard (id + exact + near-dup) at
  assembly time and records drop counts in the manifest

## Next steps (operator)

1. **Top up OpenRouter** (~$5+).
2. Run the 3 generation legs + grading (commands above; ~$2, ~2-3 h).
3. Run `bank_dataset_v4.py` → banked, checksummed `train_v4.jsonl`.
4. When ready to spend GPU time: `TRAIN_V4_COMMAND.md` (recipe unchanged) →
   RunPod merge (`MERGE_V3_RUNBOOK.md`, v4 paths) → register → 3/4-way eval →
   promotion gate. Promotion stays manual.
