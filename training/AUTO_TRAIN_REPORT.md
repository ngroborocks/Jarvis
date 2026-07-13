# Auto-Train Run — STOPPED at Phase 0 (disk gate failed)

**Mission:** reach ≥300 graded traces → train the real `qwen3:30b-a3b` brain → eval vs
stock → STOP before promotion (produce `jarvis-brain-v2` as a NEW tag, no repoint).

**Branch:** `feat/auto-train-run`, based on **`feat/teacher-prompt-v2`** (latest teacher
branch). Running **unattended**.

## Outcome: STOPPED cleanly at the Phase 0 disk gate. Nothing was trained.

Per the hard rules — *"Disk: confirm ≥150 GB free … If less, ntfy + STOP"* and *"If any
GATE fails, send ntfy and STOP cleanly — do not 'work around' a failed gate"* — the run
halted at preflight. **No batch #3 was run, no model was trained, no Ollama tag was
created, and `qwen3:30b-a3b` was not touched.**

## Phase 0 preflight gates

| Gate | Requirement | Result | |
|------|-------------|--------|---|
| Protected paths | `killswitch.py`, `supervisor.py`, `brain/`, `llm.py` clean | clean | ✅ |
| GPU | training device name contains "5090" | `NVIDIA GeForce RTX 5090` (GPU0) | ✅ |
| **Disk** | **≥ 150 GB free on C:** | **112.3 GB free** | ❌ **FAIL** |
| OpenRouter credit | ≥ $3 | $7.30 | ✅ |
| Starting graded traces (v2-preferred) | (record) | **221 / 300** (batch1_v2 99 + batch2 122) | — |

## Why STOP rather than free-space-and-proceed
- The gate literally fails: **112.3 GB < 150 GB**, and the rules say STOP, not work around it.
- Reclaimable throwaway from last night's dry run: `training/runs/` **41.3 GB** +
  Hugging Face cache **~14.6 GB** ≈ **56 GB** → would reach only ~168 GB.
- The real 30B-A3B export needs far more at peak — fp16 base download (~60 GB) + merged
  fp16 (~60 GB) + GGUF f16 (~60 GB) + Q4_K_M (~18 GB). Even at ~168 GB it would very
  likely **exhaust disk mid-merge while unattended** — precisely the failure this gate
  exists to prevent. Deleting files unattended to squeak past a safety gate, only to risk
  a doomed multi-hour 30B run, is not a safe trade.

## What the operator needs to do to resume
1. **Free disk on C: to ≥ 150 GB** (ideally **≥ 220 GB** for a comfortable 30B export):
   - `training/runs/` (41.3 GB) — throwaway 4B dry-run + daemon-test artifacts, safe to delete.
   - HF cache `~/.cache/huggingface` (14.6 GB) — throwaway 4B / fp16-base, safe to delete.
   - Consider staging the 30B fp16 merge + GGUF on a larger/second volume.
2. Re-dispatch this mission. Phase 0 will re-gate; then batch #3 → 300 → train → eval.

## State left behind
- **Unchanged:** all Ollama models (incl. `qwen3:30b-a3b`), the live brain pointer, and
  all protected files. Nothing created, promoted, or repointed.
- 221/300 graded traces remain from batches 1–2; the v2 teacher prompt is in place.
- No API spend this run (stopped before any teacher call).

_Not promoted. Not repointed. No training performed._
