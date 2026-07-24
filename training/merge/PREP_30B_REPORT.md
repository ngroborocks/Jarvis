# PREP_30B_REPORT — 30B v4 adapter ready to merge on RunPod

**Branch:** `chore/prep-30b-runpod` · **Date:** 2026-07-24
**Scope:** PREP ONLY. No pod run, no local merge, no eval, live brain untouched.
**Runbook:** [`MERGE_30B_RUNPOD.md`](MERGE_30B_RUNPOD.md) — complete and copy-pasteable.

---

## Preconditions — all verified

| Check | Result |
|---|---|
| Adapter dir `Desktop\jarvis_adapter_bank\30b-general` | present, 9 files |
| `adapter_model.safetensors` size | 5,140,199,640 B (~5.14 GB) ✅ |
| `adapter_model.safetensors` sha256 vs `manifest.json` | `b85a32f3…32db3ae` — **MATCH** ✅ |
| Base model | `unsloth/Qwen3-30B-A3B-bnb-4bit` ✅ |
| LoRA r / α | 32 / 64 ✅ |
| MoE target params | `mlp.experts.gate_up_proj`, `mlp.experts.down_proj` present in `adapter_config.json` ✅ |
| Training | 1,082 steps, final loss 0.3015, 40,198 s wall, 31.46 GiB peak VRAM |
| `Desktop\runpod_30b\merge_adapter.py` | present ✅ |
| `Desktop\runpod_30b\requirements.txt` | present ✅ (pins mirrored into the runbook) |
| `Desktop\runpod_30b\RUNPOD_30B_RUNBOOK.md` | present |
| `Desktop\runpod_30b\run_on_runpod.sh` | **present** ✅ — the one-shot retrain+merge fallback (§7) |
| `training\eval\Modelfile.brain-v3` | present ✅ — source of the qwen3 TEMPLATE + `<\|im_start\|>`/`<\|im_end\|>` stop tokens |

---

## Step 1 — Bundle: DONE

```
tar -czf N:\merges\adapter_30b_v4.tar.gz -C C:\Users\NEILG\Desktop\jarvis_adapter_bank 30b-general
```

| | |
|---|---|
| **Path** | `N:\merges\adapter_30b_v4.tar.gz` |
| **Size** | **4,695,239,607 bytes** (4.37 GiB / 4.70 GB) |
| **sha256** | **`b62eb48aa89607b596eb895c28034430eb14492667cc9ca22c320a633dcee0b1`** |
| Build time | 2 m 06 s |
| Verified | `tar -tzvf` lists all 9 files; safetensors intact at 5,140,199,640 B |

---

## Step 2 — Operator uploads to Drive (manual, not executed here)

Google Drive was chosen over GitHub because 4.37 GiB exceeds both the 100 MB repo
file limit and the 2 GB release-asset cap. No Google credentials were handled and
nothing was uploaded on the operator's behalf.

1. Drag **`N:\merges\adapter_30b_v4.tar.gz`** into Google Drive (desktop client or
   drive.google.com — the upload is resumable, so it survives a home-connection drop).
2. Right-click → **Share** → *General access* → **"Anyone with the link"** → **Copy link**.
3. Pull the **FILE_ID** out of the link — the long token between `/d/` and `/view`:
   ```
   https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456/view?usp=sharing
                                   ^-------------- FILE_ID --------------^
   ```
4. **Replace `<FILE_ID>` in the block below** (and in §2b of the runbook) with that token.

---

## Step 3 — Pod bootstrap block (paste after replacing `<FILE_ID>`)

Pod: RunPod **PyTorch 2.x**, **A100 80GB**, **≥250 GB disk**. ~$5–10, ~1.5–3 h.
Run inside `tmux`. **TERMINATE the pod when done — a *stopped* pod still bills disk.**

```bash
set -e
cd /workspace

pip install -q gdown
gdown <FILE_ID> -O adapter_30b_v4.tar.gz     # <-- replace <FILE_ID> after upload

echo "b62eb48aa89607b596eb895c28034430eb14492667cc9ca22c320a633dcee0b1  adapter_30b_v4.tar.gz" \
  | sha256sum -c -                            # must print: OK

tar -xzf adapter_30b_v4.tar.gz                # -> /workspace/30b-general
ls -la /workspace/30b-general

python -c "import torch; print('torch=='+torch.__version__)" > /workspace/torch.constraints
pip install -c /workspace/torch.constraints \
  unsloth==2026.7.2 unsloth_zoo==2026.7.2 \
  transformers==5.5.0 peft==0.19.1 bitsandbytes==0.49.2 accelerate==1.14.0 \
  trl==0.24.0 datasets==4.3.0 \
  huggingface_hub==1.23.0 hf_transfer==0.1.9 safetensors==0.8.0 \
  tokenizers==0.22.2 sentencepiece==0.2.2 protobuf==7.35.1 numpy==2.5.1
export HF_HUB_ENABLE_HF_TRANSFER=1

nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
df -h /workspace | tail -1                    # want ≥ 250 GB available
```

`gdown` handles Drive's large-file confirm token itself; this is a datacenter-speed
pull, so one shot is fine. torch is deliberately not reinstalled — the pod image
already ships a CUDA-matched build and the constraints file stops pip moving it.

### The one next command after the bootstrap block

```bash
python merge_adapter.py --adapter /workspace/30b-general --out merged_fp16_30b_v4
```

(Write `merge_adapter.py` onto the pod first with the heredoc in §3 of the runbook —
it is also version-controlled at `training/merge/merge_adapter.py`.)

Then follow the runbook: **§3.1 expert-tensor gate → §4 GGUF+Q4_K_M → §5 download,
verify sha256, TERMINATE → §6 `ollama create jarvis-brain-v4-30b`.**

---

## The correctness note that matters most

The 30B is a **MoE** model. The merge **must** go through Unsloth
`save_pretrained_merged(..., save_method="merged_16bit")` — what `merge_adapter.py`
does. A plain PEFT `merge_and_unload()` or `convert_lora_to_gguf.py` **silently
drops the fused `mlp.experts.*` tensors**, producing a model that loads and talks
but is subtly lobotomised. **That is exactly the v2 corruption.**

The runbook makes this unmissable: a warning table at the top, and a hard gate in
§3.1 that asserts on zero `mlp.experts.*` tensors in the merged output before any
GPU time is spent quantizing.

---

## Files added on this branch

| File | Purpose |
|---|---|
| `training/merge/MERGE_30B_RUNPOD.md` | the full pod runbook (this branch owns it; overwrite-on-conflict) |
| `training/merge/merge_adapter.py` | version-controlled copy of the MoE-safe merge script |
| `training/merge/PREP_30B_REPORT.md` | this report |

Nothing outside `training/` was touched. `killswitch.py`, `supervisor.py`, `brain/`,
`llm.py`, `.env`, and `OLLAMA_MODEL` are untouched.

---

## Operator's next action

**Upload `N:\merges\adapter_30b_v4.tar.gz` to Drive, share "anyone with the link",
substitute the `<FILE_ID>`, and paste the bootstrap block into a fresh A100 pod.**
