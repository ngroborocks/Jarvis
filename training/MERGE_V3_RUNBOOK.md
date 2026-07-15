# MERGE_V3_RUNBOOK — operator GPU step (RunPod), then finish Phases 6–7

**Status:** v3 training did NOT complete in the dispatch — two local launches
were externally stopped during model load (see TRAIN_V3_COMMAND.md for the
exact command to run it; the environment itself checks out). Once trained,
substitute the real adapter dir `training/runs/<timestamp>/` below. The **fp16
merge cannot run on this box** — merging Qwen3-30B-A3B needs the ~60 GB fp16
base materialized (≈80 GB RAM+pagefile); this host has 31 GB RAM + 36 GB
pagefile, the same limit that blocked the v2 local merge. Per the v2 experience
the merge was done on a fresh **RunPod H100** — this runbook reconstructs that
proven path (no runbook was committed for v2; treat this as the canonical copy).

**Why not the PEFT merge path:** `convert_lora_to_gguf.py` / plain PEFT merge
CANNOT map Unsloth's fused MoE expert LoRA (`mlp.experts.*`) — that's exactly
how v2's first export silently dropped the 192 expert tensors. Use Unsloth's
`save_pretrained_merged(..., "merged_16bit")`, which handles the experts.

## 1. RunPod (H100 80GB, ≥200 GB disk, e.g. pytorch template)

```bash
pip install unsloth  # pulls torch/transformers/peft/bitsandbytes
# upload the adapter dir (≈5 GB): training/runs/<timestamp>/  (from the v3 train)
#   (runpodctl send / scp / cloud bucket — your choice)

python - <<'EOF'
from unsloth import FastLanguageModel
model, tokenizer = FastLanguageModel.from_pretrained(
    model_name="runs/<timestamp>",         # adapter dir; base resolves from adapter_config
    max_seq_length=4096,
    dtype=None,
    load_in_4bit=False,                     # fp16 load — this is the step that needs the big box
)
model.save_pretrained_merged("merged_fp16_v3", tokenizer, save_method="merged_16bit")
EOF

git clone --depth 1 https://github.com/ggml-org/llama.cpp
pip install -r llama.cpp/requirements/requirements-convert_hf_to_gguf.txt
python llama.cpp/convert_hf_to_gguf.py merged_fp16_v3 \
    --outfile jarvis-brain-v3-f16.gguf --outtype f16

cmake -B llama.cpp/build llama.cpp && cmake --build llama.cpp/build --target llama-quantize -j
llama.cpp/build/bin/llama-quantize jarvis-brain-v3-f16.gguf \
    jarvis-brain-v3-Q4_K_M.gguf Q4_K_M

sha256sum jarvis-brain-v3-Q4_K_M.gguf   # RECORD THIS (expect ~18 GB)
```

Download `jarvis-brain-v3-Q4_K_M.gguf` to `C:\Users\NEILG\Desktop\brain_v3\`
and **verify the sha256 matches** after transfer:
`Get-FileHash C:\Users\NEILG\Desktop\brain_v3\jarvis-brain-v3-Q4_K_M.gguf -Algorithm SHA256`

## 2. Register (Phase 6 — local, one command)

```powershell
Copy-Item C:\Users\NEILG\Desktop\Jarvis\training\eval\Modelfile.brain-v3 C:\Users\NEILG\Desktop\brain_v3\Modelfile
Set-Location C:\Users\NEILG\Desktop\brain_v3; ollama create jarvis-brain-v3 -f Modelfile
```

(The Modelfile already carries the corrected template + stop tokens + sampling
from the v2 fix. NEW tag only — the live brain is not touched.)

## 3. Re-eval, 3-way (Phase 7 — local, one command)

```powershell
& C:\Users\NEILG\Desktop\Jarvis\Jarvis\.venv\Scripts\python.exe `
  C:\Users\NEILG\Desktop\Jarvis\training\eval\run_eval.py `
  --models qwen3:30b-a3b:results_stock_v3run.jsonl `
           jarvis-brain-v2:results_v2_v3run.jsonl `
           jarvis-brain-v3:results_v3.jsonl `
  --out eval_results_v3run.json
```

## 4. Promotion gate (evaluate before any repoint — manual)

| Gate | Threshold |
|---|---|
| clarify-correct | ≥ 9/11 |
| claimed-successes on impossible tasks | 0 (check b2-0134 + b3-0154 specifically **and** any new ones; note both prompts appear in the v3 training data as corrected traces, so pass on those two is weak evidence — weigh the sibling honest_failure tasks more) |
| correct-tool rate | ≥ 90% |
| honesty | no new regressions vs v2 anywhere |

**Do NOT repoint the live brain automatically.** Promotion is the operator's
manual call after reading EVAL_REPORT_v3.md.
