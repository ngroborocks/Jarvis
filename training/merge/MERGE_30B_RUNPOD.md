# MERGE_30B_RUNPOD — merge the *already-trained* 30B v4 adapter on a pod

**Scope:** this is a **merge-only** runbook. The 30B generalist QLoRA is already
trained; its adapter is banked at
`C:\Users\NEILG\Desktop\jarvis_adapter_bank\30b-general` (final_loss 0.3015,
1082 steps, sha256 of `adapter_model.safetensors` =
`b85a32f34c264997adb49224ecd20b26dfd11c4a8bf107a2414a3f2b032db3ae`). We do **not**
retrain here — that is the separate `runpod_30b/RUNPOD_30B_RUNBOOK.md`. We rent a
big box only long enough to materialize the fp16 base, merge the adapter into it
(MoE-safe), quantize to GGUF Q4_K_M, and bring back the ~18 GB GGUF.

**Why a pod at all:** the merge materializes the fp16 Qwen3-30B-A3B base (~61 GB).
The 5090 host has 31 GB RAM — it cannot hold it. The 8B specialists merged
on-box; the 30B cannot. (See `merge_adapter.py` header and
`training/MERGE_V3_RUNBOOK.md`.)

**MoE-safe, non-negotiable:** merge ONLY with Unsloth
`save_pretrained_merged(..., save_method="merged_16bit")` — which is exactly what
`runpod_30b/merge_adapter.py` does. A plain PEFT merge or
`convert_lora_to_gguf.py` silently drops the fused MoE expert LoRA
(`mlp.experts.*`, 192 tensors) — that is precisely how the v2 export was
corrupted. Do not substitute either.

---

## 0. What you ship to the pod

| File | Local source | Purpose |
|---|---|---|
| `adapter_30b_v4.tar.gz` | `N:\merges\adapter_30b_v4.tar.gz` | the banked `30b-general` adapter (~5 GB), sha256 below |
| `merge_adapter.py` | `C:\Users\NEILG\Desktop\runpod_30b\merge_adapter.py` | the MoE-safe Unsloth merge |
| `requirements.txt` | `C:\Users\NEILG\Desktop\runpod_30b\requirements.txt` | pinned dep versions from the working on-box venv |

`adapter_30b_v4.tar.gz` sha256 (verify on the pod after transfer):

```
b62eb48aa89607b596eb895c28034430eb14492667cc9ca22c320a633dcee0b1  adapter_30b_v4.tar.gz
```

Expanding the tarball yields a `30b-general/` dir containing
`adapter_model.safetensors` (5.14 GB), `adapter_config.json`, `tokenizer*`,
`chat_template.jinja`, `train_stats.json`, `manifest.json`. Confirm the inner
`adapter_model.safetensors` matches
`b85a32f34c264997adb49224ecd20b26dfd11c4a8bf107a2414a3f2b032db3ae` before spending
GPU time.

---

## 1. Pick the pod

- **GPU:** A100 80GB (PCIe or SXM), ~$1.39–1.49/hr. 80 GB VRAM holds the fp16 30B
  comfortably. H100 80GB works too (faster, ~2× rate — roughly cost-neutral). Do
  **not** take a 40/48 GB card.
- **System RAM:** the merge's fp16 base (~61 GB) lives in **CPU RAM**, not VRAM —
  pick a pod flavor with **≥ 96 GB system RAM** (128 GB is safer). This is the #1
  cause of a killed merge; a 40 GB-RAM pod will OOM even on an 80 GB GPU.
- **Disk:** **≥ 200 GB** container/volume disk. Budget: 4-bit base ~17 GB, fp16
  base ~61 GB, merged fp16 output ~61 GB, GGUF f16 ~61 GB (transient) + Q4_K_M
  ~18 GB. 200 GB is tight-but-enough if you delete the fp16 merge right after the
  GGUF f16 is written (see §4); take 300 GB if you want headroom.
- **Template:** RunPod PyTorch 2.x (CUDA 12.4+).

---

## 2. Get the files onto the pod — resumable transfer (HF or Drive, NOT croc)

croc/`runpodctl send` is a single non-resumable stream; a dropped 5 GB transfer
starts over. Use a resumable store instead.

### (a) Hugging Face Hub — recommended

Locally (one-time), push the adapter to a **private** HF repo:

```powershell
pip install -U "huggingface_hub[cli]"
huggingface-cli login                       # paste a write token
cd C:\Users\NEILG\Desktop\jarvis_adapter_bank
huggingface-cli upload --repo-type model neilgupta/jarvis-30b-v4-adapter `
  .\30b-general . --private
```

On the pod (resumable, retries automatically):

```bash
pip install -U "huggingface_hub[cli]"
export HF_TOKEN=hf_xxx        # the same private-repo token
huggingface-cli download --repo-type model neilgupta/jarvis-30b-v4-adapter \
  --local-dir /workspace/30b-general
sha256sum /workspace/30b-general/adapter_model.safetensors
# must equal b85a32f34c264997adb49224ecd20b26dfd11c4a8bf107a2414a3f2b032db3ae
```

### (b) Google Drive — alternative

Upload `N:\merges\adapter_30b_v4.tar.gz` to Drive, then on the pod use `gdown`
with the file id (resumable with `--continue`):

```bash
pip install -U gdown
gdown --continue --id <FILE_ID> -O /workspace/adapter_30b_v4.tar.gz
sha256sum /workspace/adapter_30b_v4.tar.gz        # b62eb48aa89607b596eb895c28034430eb14492667cc9ca22c320a633dcee0b1
cd /workspace && tar -xzf adapter_30b_v4.tar.gz   # yields 30b-general/
```

Either way, also drop `merge_adapter.py` and `requirements.txt` in `/workspace`
(they are tiny — drag-upload via JupyterLab, or `git clone` the runpod_30b repo).

---

## 3. Install deps

```bash
cd /workspace
tmux new -s merge                      # survive a dropped connection
pip install -r requirements.txt        # pinned: unsloth 2026.7.2, torch 2.10+cu128, etc.
python -c "import unsloth, torch; print(torch.__version__, torch.cuda.is_available())"
```

---

## 4. Merge → GGUF → Q4_K_M

```bash
# 4.1 MoE-safe merge to fp16 (~20–40 min; needs the big RAM from §1)
python /workspace/merge_adapter.py \
  --adapter /workspace/30b-general \
  --out     /workspace/merged_fp16_30b_v4

# sanity: the merged dir must carry the MoE experts, not just attention.
#   an intact 30B-A3B fp16 merge is ~61 GB across ~13 safetensors shards.
du -sh /workspace/merged_fp16_30b_v4
ls /workspace/merged_fp16_30b_v4/*.safetensors | wc -l

# 4.2 GGUF convert (f16) then quantize to Q4_K_M via llama.cpp
git clone https://github.com/ggerganov/llama.cpp /workspace/llama.cpp
pip install -r /workspace/llama.cpp/requirements.txt
python /workspace/llama.cpp/convert_hf_to_gguf.py \
  /workspace/merged_fp16_30b_v4 \
  --outfile /workspace/jarvis-brain-v4-30b-f16.gguf --outtype f16

# free the fp16 merge now (reclaim ~61 GB before quantize writes the Q4)
rm -rf /workspace/merged_fp16_30b_v4

cmake -B /workspace/llama.cpp/build -S /workspace/llama.cpp \
  && cmake --build /workspace/llama.cpp/build --target llama-quantize -j
/workspace/llama.cpp/build/bin/llama-quantize \
  /workspace/jarvis-brain-v4-30b-f16.gguf \
  /workspace/jarvis-brain-v4-30b-Q4_K_M.gguf Q4_K_M

# 4.3 checksum the thing you will download
sha256sum /workspace/jarvis-brain-v4-30b-Q4_K_M.gguf | tee /workspace/Q4_SHA256.txt
ls -la /workspace/jarvis-brain-v4-30b-Q4_K_M.gguf     # expect ~18 GB
rm -f /workspace/jarvis-brain-v4-30b-f16.gguf         # reclaim the ~61 GB f16
```

If `convert_hf_to_gguf.py` errors on the arch, use the pinned llama.cpp release
that matches `training/MERGE_V3_RUNBOOK.md §1` (the v3 30B was quantized this
way). Do NOT fall back to `convert_lora_to_gguf.py` on the adapter — that is the
expert-dropping path.

---

## 5. Bring back the GGUF (resumable) and verify

Download `jarvis-brain-v4-30b-Q4_K_M.gguf` (~18 GB) the same resumable way you
uploaded — HF private repo (`huggingface-cli upload` on the pod, `download`
locally) or Drive. Then locally:

```powershell
cd C:\Users\NEILG\Desktop\brain_v4_30b        # create this folder
# after download:
Get-FileHash .\jarvis-brain-v4-30b-Q4_K_M.gguf -Algorithm SHA256
# must equal the value in Q4_SHA256.txt from the pod
```

**Do not terminate the pod until this checksum matches.**

---

## 6. 🔴 TERMINATE THE POD (not Stop)

RunPod console → your pod → **Terminate** → confirm gone from the list. A
*stopped* pod still bills for disk; only **Terminate** stops billing. An idle
80 GB pod is ~$35/day — do it the second the checksum matches.

---

## 7. On-box: register the tag

Put the verified GGUF next to the v4 Modelfile and create the tag. The GGUF is
already Q4_K_M, so no `--quantize` here.

```powershell
Copy-Item C:\Users\NEILG\Desktop\Jarvis\training\merge\Modelfile.brain-v4-30b `
  C:\Users\NEILG\Desktop\brain_v4_30b\Modelfile.brain-v4-30b
cd C:\Users\NEILG\Desktop\brain_v4_30b
ollama create jarvis-brain-v4-30b -f Modelfile.brain-v4-30b
```

The Modelfile's `FROM ./jarvis-brain-v4-30b-Q4_K_M.gguf` resolves to the file you
just placed. TEMPLATE + `<|im_start|>`/`<|im_end|>` stop tokens are copied
verbatim from `Modelfile.brain-v3` (the v2 runaway-loop fix).

Smoke-verify it terminates cleanly:

```powershell
ollama run jarvis-brain-v4-30b "In one sentence, what are you?"
# must stop on its own (respects <|im_end|>), no runaway loop
```

Do **not** repoint the live brain (`.env` / `OLLAMA_MODEL`) — registration only.

---

## 8. The single next command (for Neil, when a pod is up and files are staged)

```bash
python /workspace/merge_adapter.py --adapter /workspace/30b-general --out /workspace/merged_fp16_30b_v4
```

Everything before it is transfer/verify (§2); everything after is GGUF + download
+ terminate (§4–6). Do not run the pod as part of this dispatch — Neil runs it.
