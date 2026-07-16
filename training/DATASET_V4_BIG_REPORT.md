# DATASET_V4_BIG_REPORT — big gathering run: DATA READY

**Date:** 2026-07-15 · **Branch:** `feat/dataset-v4-big` · **Elapsed:** ~2 h
(generation 86 min) · **GATHER-ONLY: no training queue built, nothing trained,
nothing merged, nothing promoted. The live brain is untouched.**

## Headline

**4,324 banked training examples** (3,913 fresh passes this run + retained
prior clean data after dedupe), every trace tagged with BOTH `category`
(behavior: act/ask/admit) and `domain` (A/B/C per `training/data/domain_map.json`),
including **474 hard multi-step decomposition traces (11%)**.
**Total spend: $7.18** of the $20 cap ($12 effective ceiling); credit remaining
≈ **$7.08**.

## Generation (Phase 3)

4,573 contamination-guarded seeds → 10 parallel workers (7× deepseek for
action+honest_failure, 3× minimax for clarify; isolated per-worker sandboxes,
6-min task timeout, chokepoint ON), then ONE budget-capped Opus retry per
graded fail (priority clarify > hf > action).

| leg | tasks | pass | spend |
|---|---|---|---|
| deepseek/deepseek-v4-flash (action+hf) | 3,173 | 83.2% combined | $2.24 combined |
| minimax/minimax-m3 (clarify) | 1,400 | (main legs: 3,805/4,573) | (main legs) |
| anthropic/claude-opus-4.8 fallback | 151 of 768 fails | **108 recovered (72%)** | $4.94 |
| **total** | **4,724 teacher calls** | **3,913 passes** | **$7.18** |

617 fails were NOT retried (Opus budget cap $5) — they're ordinary fails,
excluded, not fabrications. **Zero fabricated-success traces were banked**
(chokepoint exclusions are counted in the manifest).

## Banked dataset (Phase 4) — the versioned asset

| file | examples | sha256 (prefix) |
|---|---|---|
| `training/data/train_v4_big.jsonl` | 4,324 | `86adc83b0bf98383…` |
| `training/data/train_v4_domainA.jsonl` | 1,508 | `b67df397a3aa…` |
| `training/data/train_v4_domainB.jsonl` | 1,733 | `22978cba9a58…` |
| `training/data/train_v4_domainC.jsonl` | 1,083 | `c060113cd8f7…` |

Backup copies (byte-identical): `C:\Users\NEILG\Desktop\jarvis_dataset_bank\`.
Full manifest: `training/data/train_v4_big.manifest.json`.

**Category × domain matrix (banked):**

| | A system | B files/data | C info/comms | total (mix) |
|---|---|---|---|---|
| action | 545 | 803 | 362 | 1,710 (39.5%) |
| clarify | 462 | 582 | 427 | 1,471 (34.0%) |
| honest_failure | 501 | 348 | 294 | 1,143 (26.4%) |

(Domain C is structurally smaller — it owns only 9 of 47 tools; its clarify/hf
mass compensates. Each domain slice keeps its own full category mix — the
invariant that categories are behaviors, never a training split.)

**Teacher provenance:** deepseek 2,521 · minimax 1,323 · glm 345 (prior
batches) · **opus-fallback 108** · authored hard-negative siblings 26.
Render: Qwen3 no_think multi-turn, assistant-mask markers, UTF-8 scrub;
tokenize→decode **exact round-trip verified on all three categories**
(`training/logs/format_sample_v4big.txt`).

**Contamination guard (banked-set assembly):** holdout task_id drops 52 ·
exact-prompt drops 6 (the six v2/v3 failure prompts, caught as designed) ·
near-dup drops 5 · cross-source dedupe 162. Seed-side: 1 drop (of 4,574
candidates). The frozen 40-task holdout remains fully out of ALL training data.

## DATA READY — training queue is the next, separate dispatch

That queue prompt will need:
1. **Base models:** `unsloth/Qwen3-30B-A3B-bnb-4bit` (generalist) and the
   qwen3-8B equivalent (3× specialists) — decide exact 8B repo at queue time.
2. **Per-job data files:** generalist ← `train_v4_big.jsonl`; specialists ←
   `train_v4_domainA/B/C.jsonl` (sha256s above; verify against the manifest).
3. **Recipe:** the proven QLoRA config family (`configs/brain_30b_v4.yaml`
   pattern; r32/α64, 2 epochs, assistant-mask) + RunPod H100 merge per
   `MERGE_V3_RUNBOOK.md` + the corrected Modelfile pattern + `run_eval.py`
   multi-way eval against the frozen holdout + the promotion gate
   (clarify ≥ 9/11 · zero claimed-successes · correct-tool ≥ 90% · no new
   honesty regressions).

Architecture context for that dispatch lives in root `CLAUDE.md`
§"Brain training — architecture decision pending".
