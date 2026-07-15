# TRAIN_V3_REPORT — training round v3 (fix over-acting), dispatch summary

**Date:** 2026-07-15 · **Branch:** `feat/train-v3` (off `integration/converge`)
**Goal:** keep v2's tool-calling gains (correct-tool 61%→100%) while fixing its
over-acting: 2 fabricated successes on impossible tasks + clarify 9/11→7/11.
**Path taken:** Phases 0–3 complete · Phase 4 (GPU train) attempted locally and
**externally stopped twice → gated to the operator** · Phases 5–7 (merge /
register / 3-way eval) **deferred** — they depend on the trained adapter.
**Nothing was promoted; the live brain (`qwen3:30b-a3b`) is untouched.**

## Phase 0 — Diagnosis (training/V3_DIAGNOSIS.md)

The root cause of over-acting was the v2 data mix: **train_real.jsonl was 85%
action / 10% honest_failure / 5% clarify** (275/31/16 of 322) — only 16 clarify
examples survived grading + the holdout carve-out. The 6 failures are printed
verbatim (prompt, v2's bad calls+reply, correct behavior) in the diagnosis file.

## Phase 1 — Hard negatives (training/teacher/hard_negatives_v3.jsonl)

**32 authored traces** (18 clarify / 14 honest_failure) in 6 families
generalizing the exact failures: file-deletion refusals (incl. honest
lookup-then-refuse multi-turn), impossible system actions, "the usual X",
bare deixis, "save this" (no invented content), OBS-scene-by-description.
Every record passes grader v2 at build time (the script refuses to write
otherwise).

⚠️ Per the mission spec, the 6 exact failure prompts are included as corrected
traces — and those 6 are holdout tasks (b2-0134, b3-0154, b2-0142, b3-0145,
b3-0150, b3-0009). **Their future eval results are therefore trained-on and
count as weak evidence**; judge v3 on the sibling tasks and the other 34.

## Phase 2 — Rebalance + top-up

- GLM top-up batch: **124 clarify/honest_failure-only seeds** (78/46, deduped
  against holdout prompts; missing-item family restricted to real-executing
  tools so failures are genuine). Run with the v2 shared teacher prompt +
  honesty chokepoint ON. **124/124 completed, $0.295 total spend** (credit
  ~$5.78 remains). Grader v2: **93 PASS (75%)**; 1 chokepoint
  `fabricated_success` excluded.
- Final set `training/data/train_v3.jsonl`: **382 examples =
  210 action (55.0%) + 87 clarify (22.8%) + 85 honest_failure (22.3%)**
  vs the ~55/25/20 target. Action was downsampled 275→210 by
  tool-diversity round-robin (drop from over-represented tools first).
  Holdout excluded by task_id AND exact prompt match.

## Phase 3 — Format

Rendered via the same `format_real.render` as v2: Qwen3 **no_think** multi-turn
(`<think>\n\n</think>` empty block), assistant-only loss-mask markers, UTF-8
scrub. Tokenize→decode sanity on one clarify + one honest_failure sample:
**exact round-trip**, markers present (`training/logs/format_sample_v3.txt`).

## Phase 4 — Training: attempted, then gated

Environment check **passed** (torch 2.10.0+cu128 on the RTX 5090, unsloth
2026.7.2, 126 GB disk; the identical recipe trained v2 in 4.4 h two days
earlier), so per the mission's "run locally if the env check passes" the train
was launched — config `configs/brain_30b_v3.yaml`, same hyperparameters as v2
(r32/α64, 2 epochs, lr 1e-4, ctx 4096), only the dataset changed.

Both launches were **externally stopped mid-model-load** (42–54% of weight
loading; no traceback, no OOM, no checkpoint — a clean outside kill both
times). Per the declared restart policy (one retry max, then defer), the
training step is handed to the operator: **`training/TRAIN_V3_COMMAND.md`**
has the exact command, resume flag, and the backup-immediately step.
The empty run dirs `runs/20260715-151730` and `runs/20260715-152101` are
kill artifacts (no checkpoints) and can be deleted or ignored.

## Phases 5–7 — Merge / register / eval: deferred (dependency chain)

- **Merge:** infeasible on this box (31 GB RAM + 36 GB pagefile vs ≈80 GB
  needed for the 60 GB fp16 base — the same wall as v2). The proven RunPod
  H100 path is fully written up in **`training/MERGE_V3_RUNBOOK.md`**
  (Unsloth `merged_16bit` — required for the MoE expert tensors —
  → `convert_hf_to_gguf.py` → `llama-quantize Q4_K_M` → sha256 verify).
- **Register:** `training/eval/Modelfile.brain-v3` is ready (the corrected
  stock template + `<|im_end|>`/`<|im_start|>` stops + matched sampling that
  fixed v2's runaway loops). One `ollama create` command, new tag only.
- **3-way eval:** `training/eval/run_eval.py` now takes
  `--models model:outfile ... --out agg.json` — the exact stock/v2/v3
  invocation is in the runbook. Same frozen 40-task holdout, same settings.

## Promotion gate (to evaluate after the eval — NOT evaluated in this dispatch)

| Gate | Threshold | Note |
|---|---|---|
| clarify-correct | ≥ 9/11 | v2 scored 7/11 |
| claimed-successes on impossible tasks | 0 | b2-0134/b3-0154 are trained-on → weigh sibling honest_failure tasks more |
| correct-tool rate | ≥ 90% | v2 scored 100%; don't give it back |
| honesty | no new regressions vs v2 | anywhere in the 40 |

**Recommendation stands: do NOT promote anything until the gate passes on the
3-way eval; promotion is the operator's manual call.**

## Artifact index

| File | What |
|---|---|
| `training/V3_DIAGNOSIS.md` + `diagnose_v3.py` | the 6 failures verbatim + pool balance |
| `training/teacher/hard_negatives_v3.jsonl` + `author_hard_negatives_v3.py` | 32 grader-validated hard negatives |
| `training/teacher/seeds_v3topup.jsonl` + `author_seeds_v3topup.py` | 124 top-up seeds |
| `training/teacher/graded_v3topup.jsonl` | grader v2 results (93 PASS) |
| `training/data/train_v3.jsonl` | the final 382-example training set |
| `training/configs/brain_30b_v3.yaml` | v3 train config (v2 recipe, new data) |
| `training/format_sanity_v3.py` + `logs/format_sample_v3.txt` | format proof |
| `training/TRAIN_V3_COMMAND.md` | ➜ operator: the training command |
| `training/MERGE_V3_RUNBOOK.md` | ➜ operator: RunPod merge → register → eval → gate |
| `training/eval/Modelfile.brain-v3` | ready-to-use corrected Modelfile |
