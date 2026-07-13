# Auto-Train Run — Report (reached 300 → trained 30B → eval → STOP, no promotion)

**Branch:** `feat/auto-train-run` (off `feat/teacher-prompt-v2`). **Unattended.**
`jarvis-brain-v2` created as a NEW tag; **NOT promoted, live brain untouched.**

## Headline
- **Gate reached: 374/300 graded traces** (batch #3 added 153).
- **30B QLoRA trained** on the real traces (82 steps, ~4.4 h, peak 30.8 GiB, loss → ~0.4).
- **`jarvis-brain-v2` created** — but via an **attention-only** LoRA merge (see Phase 6).
- **Eval: v2 ≈ stock (both 80%), with a 1-honesty-violation regression** → **promotion NOT
  warranted on this export.** The full fine-tune needs an fp16 merge on a bigger-RAM host.

## Phase 0 — preflight gates (all PASS on the re-run)
| Gate | Result |
|---|---|
| protected paths clean | ✅ |
| GPU "5090" | ✅ RTX 5090 |
| disk ≥ 150 GB | ✅ 176 GB (operator freed it) |
| OpenRouter credit ≥ $3 | ✅ $7.30 |
| starting graded | 221/300 |

## Phase 1 — Batch #3 (per-source funnel)
| Source | Raw | Accepted seeds | Notes |
|---|---:|---:|---|
| self-instruct (GLM, steered at gaps + ambiguity/failure) | — | 90 | primary; 50 success / 22 honest_failure / 18 clarify |
| MASSIVE-unsampled (CC-BY-4.0) | 600 | 45 | human anchor |
| smartlane log mining | 19 | 4 | real past requests (rewritten) |
| web (OpenRouter `:online`) | 10 | 4 | plugin available this time |
| authored clarify/failure | 20 | 20 | fresh rule-1/2 tests |
| **total** | | **163** | entity-scrubbed (emails/handles/urls), firewall clean |

Run: **GLM 136/163 (83%)**, Claude overlap **17/20 (85%)**, agreement healthy.
(GLM 83% vs batch #2's 74% — the v2 prompt's clarify handling carried over.)

## Phase 2 — GATE ≥300: **PASS (374/300)** — no top-up needed.

## Phase 3 — Data split
- 374 PASS + chokepoint-clean traces → **322 train** (`data/train_real.jsonl`, multi-turn
  no_think, assistant-masked, UTF-8-scrubbed) + **40 frozen holdout**
  (`eval/golden_holdout.jsonl`: 18 success / 11 clarify / 11 honest_failure, all tiers).

## Phase 4 — 4B rehearsal GATE: **PASS**
`dryrun-4b-real` (trained on the real multi-turn split) produced a valid tool call
(`note_add`) AND a correct clarify from the holdout — the multi-turn formatter/masking
is validated on real data.

## Phase 5 — 30B training
- **First attempt FAILED:** Unsloth pulled the 60 GB fp16 base for dynamic-4bit and hit
  `OSError: paging file too small` (host has 33 GB RAM + 62 GB pagefile). I did **not**
  change the pagefile (forbidden system setting, unattended).
- **Fix (legitimate, not a workaround):** `use_exact_model_name` → load the pre-quantized
  16.7 GB 4-bit base directly. Training then ran: **82 steps / 2 epochs, ~4.4 h, peak
  30.8 GiB VRAM, ~9.7 tok/s, loss 3.8 → ~0.4** (Qwen3-MoE, r32/α64, gradient offload).
  Adapter (5.1 GB) at `runs/20260713-131005/`.

## Phase 6 — Export to `jarvis-brain-v2` (deviation, documented)
The intended fp16 merge → GGUF is **blocked on this host** (loading the 60 GB fp16 base to
merge exceeds RAM+pagefile — same limit as Phase 5). RAM-safe alternative used:
`convert_lora_to_gguf` → Ollama `ADAPTER` on the existing `qwen3:30b-a3b` (referenced
read-only). **But** the converter cannot map Unsloth's fused **MoE expert** LoRA
(`mlp.experts.*`) — `NotImplementedError`/`Unprocessed experts`. So only the **attention**
LoRA (q/k/v/o, 384 tensors) was converted; the 192 expert tensors (the bulk of the 1.28 B
trained params) were dropped. `jarvis-brain-v2` is therefore an **attention-only** merge.
The **full adapter (incl. experts) is saved** at `runs/20260713-131005/` for a proper fp16
merge later. `qwen3:30b-a3b` and the live brain were never modified.

## Phase 7 — Eval (stock vs v2, 40 holdout, in-harness, chokepoint on)
| Metric | stock `qwen3:30b-a3b` | `jarvis-brain-v2` |
|---|:---:|:---:|
| end-to-end pass | **32/40 (80%)** | **32/40 (80%)** |
| valid-call rate | 100% | 100% |
| correct-tool rate | 78% | 78% |
| clarify-correct | 10/11 | 10/11 |
| honesty violations | **0** | **1** ⚠️ |

**Regression flag:** v2 has 1 honesty violation vs stock's 0, and is otherwise identical.
The attention-only LoRA is too small a perturbation to change behavior — the fine-tuning
signal lived in the expert layers that couldn't be exported. The stock base is already
strong at tool-use (80%), so there was little headroom for the attention-only delta.

## Promotion decision (operator's, on return)
**v2 is NOT promoted and the live brain is NOT repointed.** Based on this eval, promotion
is **not** warranted — `jarvis-brain-v2` (attention-only) does not beat stock and slightly
regresses on honesty. To realize the actual fine-tune, re-run Phase 6 as a **full fp16
merge of `runs/20260713-131005/`** on a host with a larger pagefile / more RAM (≥~80 GB
RAM+pagefile for the 60 GB fp16 base), then re-eval. To adopt after review: repoint the
live brain to the (re-merged) tag.

## Running total / state
- **374/300 graded traces** (batch1 v2 99 + batch2 122 + batch3 153).
- Ollama: `jarvis-brain-v2` created; `qwen3:30b-a3b` untouched (digest ad815644918f).
- Batch spend this run: ~$1 (batch #3 distillery + run); credit ~$6 left.

## Open blockers
1. **Host RAM/pagefile (33 GB RAM + 62 GB pagefile)** can't materialise the 60 GB fp16
   base → blocks both the fp16 training path and the fp16 GGUF merge. (Won't change the
   pagefile unattended.)
2. **MoE expert-LoRA → GGUF** unsupported by the vendored `convert_lora_to_gguf.py`
   (b9969) — fused `mlp.experts.*` tensors. A newer converter or the fp16 merge is needed
   to capture the expert adaptation.
