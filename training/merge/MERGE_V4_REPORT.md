# MERGE_V4_REPORT — merge + register v4 adapters

**Date:** 2026-07-24 · **Host:** RTX 5090 (32 GB) + RTX 4070 Ti · **Ollama:** 0.30.6
**Branch:** `feat/train-queue-v4`

Merge + register the four banked v4 QLoRA adapters as NEW Ollama tags. The three
8B specialists were merged + registered fully **on-box**; the 30B generalist is
**prepared only** (bundle + runbook) — Neil runs the pod. The live brain was NOT
repointed; no eval was run.

---

## Per-adapter status

| Adapter | Ollama tag | Status | Smoke | Commit |
|---|---|---|---|---|
| 8b-domainA (system/apps/desktop) | `jarvis-brain-v4-8b-domainA:latest` (`f1e6328ebd88`) | ✅ registered | PASS | `a41ae2c` |
| 8b-domainB (files/notes/data) | `jarvis-brain-v4-8b-domainB:latest` (`7b4350fe9936`) | ✅ registered | PASS | `561f321` |
| 8b-domainC (info/web/meta/comms) | `jarvis-brain-v4-8b-domainC:latest` (`a447cb64e413`) | ✅ registered | PASS | `6cce040` |
| 30b-general | `jarvis-brain-v4-30b` (pending pod) | 🟡 prepared only | n/a | `1635691` |

All three 8B tags are 5.0 GB (Q4_K_M). Preconditions verified before any work:
all four adapter `adapter_model.safetensors` sha256 matched their manifests; N:
had 1.2 TB free; Ollama was idle (nothing to unload).

---

## Source → output sha256

| Adapter | Source adapter sha256 (`adapter_model.safetensors`) | Output Q4_K_M GGUF sha256 |
|---|---|---|
| 8b-domainA | `eab0481a810390c1d870e8e208b584bd06dc4d692495d9a3a683d964bad4481b` | `2b35524acef9c2f2e6642558230f5c1ea148fb50789c41a1f4b1897f740568a8` |
| 8b-domainB | `e5387f7117135734762db4a861d4ecbfc244cd108ae9217e00a521cbc8efffba` | `1c75ea2997c493cdb6426727b3c0a4dba263bb42461f86c8c39e7c8058c66943` |
| 8b-domainC | `55e5aaf94c71b2f4241fb69adbf7d88d73f7f3c7b0703ed7d915f315f1c9762e` | `16d4bdbbb0f95d9b2142050b7f0dd68e690d3b87b3d7a9c3b8fba4e0d54f59f4` |
| 30b-general | `b85a32f34c264997adb49224ecd20b26dfd11c4a8bf107a2414a3f2b032db3ae` | (produced on pod) |

30B bundle: `N:\merges\adapter_30b_v4.tar.gz` sha256
`b62eb48aa89607b596eb895c28034430eb14492667cc9ca22c320a633dcee0b1`.

Kept Q4_K_M GGUFs at `N:\merges\gguf\jarvis-brain-v4-8b-domain{A,B,C}-Q4_K_M.gguf`.

---

## Quant method used, and WHY (native vs llama.cpp)

**Fallback path (llama.cpp) was required — native import failed.** The intended
first choice, `ollama create --quantize q4_K_M` directly from the merged
safetensors dir, failed on all Qwen3 models:

```
Error: unsupported architecture "Qwen3ForCausalLM"
```

Ollama 0.30.6 cannot native-import Qwen3 dense safetensors. Used the documented
contingency for every specialist:

1. **Merge (MoE-safe):** `runpod_30b/merge_adapter.py` — Unsloth
   `save_pretrained_merged(..., "merged_16bit")`. Deliberately NOT a PEFT /
   `convert_lora_to_gguf` merge (that drops fused MoE experts — the v2
   corruption). fp16 base `unsloth/qwen3-8b` (~16 GB) was pulled once to the HF
   cache on the first (domainA) merge and reused for B/C.
2. **Convert:** llama.cpp `convert_hf_to_gguf.py` (pure Python, run in the
   training venv) → f16 GGUF (~16.4 GB).
3. **Quantize:** prebuilt CPU `llama-quantize.exe` (release **b10107**) → Q4_K_M
   (~5.03 GB, ~50 s each).
4. **Register:** `ollama create <tag> -f <Modelfile>` importing the Q4_K_M GGUF
   directly (no `--quantize`). Each Modelfile's TEMPLATE + `<|im_start|>` /
   `<|im_end|>` stop tokens + sampling are copied **verbatim** from
   `training/eval/Modelfile.brain-v3` (the v2 runaway-loop fix).

The v3 30B was GGUF-quantized the same way (`MERGE_V3_RUNBOOK.md §1`), so this is
a proven path for this project, not an improvisation.

### Tooling (not in git — recreate if pruned)
- llama.cpp clone: `C:\Users\NEILG\Desktop\llama.cpp` (`git clone --depth 1 https://github.com/ggml-org/llama.cpp`).
- CPU quantize binary: `N:\merges\llamacpp_bin\llama-quantize.exe` (from `llama-b10107-bin-win-cpu-x64.zip`).

---

## Smoke results (each must terminate on `<|im_end|>`, no runaway loop)

| Tag | Prompt | Output | Verdict |
|---|---|---|---|
| domainA | "…what are you?" | "I'm a large language model designed to answer questions, provide information, and engage in conversation." | ✅ clean stop, ~5.5 s |
| domainB | "…what are you?" | "I am an AI assistant designed to help with a wide range of tasks, from answering questions and providing explanations to creative writing and problem-solving." | ✅ clean stop |
| domainC | "…what are you?" | "I am a large language model developed by Alibaba Group, designed to assist with a wide range of tasks and provide helpful information." | ✅ clean stop |

None exhibited the v2 bare-Modelfile runaway loop — the stop tokens are honored.

**One incident, resolved:** heavy Unsloth jobs launched as *background* tasks
were killed mid-run under memory pressure (host has 31 GB RAM, ~9 GB free; the
fp16 base load spikes it). A killed background wrapper's orphaned child collided
with a foreground merge on domainB's output dir
(`No such file model-00004-of-00004.safetensors`). Recovery: deleted the dir,
confirmed no live Python/VRAM, re-merged domainB cleanly. **All heavy steps were
subsequently run in the foreground** — every A/B/C merge/convert/quantize used to
produce the committed GGUFs ran foreground and clean.

---

## Disk before / after

| Drive | Before | After | Net | What landed |
|---|---|---|---|---|
| N: | 708 GB used (1.2 TB free) | 755 GB used (1.1 TB free) | +47 GB | 3× Q4_K_M GGUF (15 GB) + 30B tarball (4.4 GB) + llama.cpp CPU bin (62 MB) + logs |
| C: | 660 GB used (271 GB free) | 676 GB used (255 GB free) | +16 GB | HF cache fp16 base `unsloth/qwen3-8b` + llama.cpp clone |

All fp16 merge dirs and f16 GGUF intermediates were deleted after each
specialist; only the three Q4_K_M GGUFs are kept as registration source
artifacts. Peak transient usage during a merge was ~+32 GB on N: (16 GB fp16 dir
+ 16 GB f16 GGUF), reclaimed immediately after quantize.

---

## The single next command — 30B pod (Neil runs it)

After staging the adapter on an A100-80GB pod (≥96 GB RAM, ≥200 GB disk) per
`MERGE_30B_RUNPOD.md §1–3`:

```bash
python /workspace/merge_adapter.py --adapter /workspace/30b-general --out /workspace/merged_fp16_30b_v4
```

Then GGUF → Q4_K_M → download+verify → **TERMINATE**, and on-box
`ollama create jarvis-brain-v4-30b -f Modelfile.brain-v4-30b` (full sequence in
`MERGE_30B_RUNPOD.md §4–7`). **Do not repoint the live brain.**

## The next command — run eval (NOT run here)

The three 8B specialist tags exist now; the 30B generalist arm needs the pod
first. The generalist-vs-baseline holdout comparison, once `jarvis-brain-v4-30b`
is registered:

```bash
cd C:\Users\NEILG\Desktop\Jarvis\training\eval
..\.venv\Scripts\python.exe run_eval.py \
  --models jarvis-brain-v4-30b:results_v4_30b.jsonl \
           qwen3:30b-a3b:results_stock.jsonl \
           jarvis-brain-v3:results_v3.jsonl \
  --out eval_results_v4.json
```

Note: the **3×8B specialist arm** (the other side of the 30B-generalist-vs-3×8B
experiment) is not a drop-in for `run_eval.py` — it needs the domain
manager/router to dispatch each holdout task to A/B/C, which is not yet built.
The specialists can be smoke/spot-checked individually now, but the head-to-head
experiment waits on both the 30B tag and the router.

---

## Guardrails honored

Never touched: `killswitch.py`, `supervisor.py`, `brain/`, `llm.py`, `.env` /
`OLLAMA_MODEL`. Live brain not repointed. `run_eval.py` not run. All new files
under `training/merge/`. Merges used ONLY Unsloth `merged_16bit` (never a PEFT /
`convert_lora_to_gguf` merge).
