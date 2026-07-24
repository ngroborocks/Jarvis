# MERGE_30B_RUNPOD — ship the banked v4 adapter to a pod, get back a Q4_K_M GGUF

**What this is:** the 30B v4 QLoRA adapter is already trained and banked on the box.
This runbook takes it from `Desktop\jarvis_adapter_bank\30b-general` to a registered
`jarvis-brain-v4-30b` Ollama tag, doing the RAM-hungry fp16 merge on a rented A100.

**What this is NOT:** it does not re-train, does not run eval, and does not repoint
the live brain. The last step creates a **new** Ollama tag and stops.

---

## ⚠️ READ THIS FIRST — the one way to corrupt this model

The 30B is **Qwen3-30B-A3B, a Mixture-of-Experts model**. Its LoRA touches the
*fused expert* tensors (`mlp.experts.gate_up_proj`, `mlp.experts.down_proj` — see
`target_parameters` in `adapter_config.json`).

**The merge MUST use Unsloth `save_pretrained_merged(..., save_method="merged_16bit")`**
— which is exactly what `merge_adapter.py` (§3) does.

| Path | Result |
|---|---|
| ✅ Unsloth `save_pretrained_merged` / `merged_16bit` | experts merged correctly |
| ❌ plain PEFT `merge_and_unload()` | **silently drops the fused expert tensors** |
| ❌ `llama.cpp/convert_lora_to_gguf.py` | **silently drops the fused expert tensors** |

"Silently" is the danger: you get a model that loads, talks, and is subtly lobotomised.
**This is exactly how the v2 export was corrupted.** §3.1 contains a hard verification
step — do not skip it, and do not proceed past it if the expert count is zero.

---

## 0. Artifact being shipped

| Field | Value |
|---|---|
| Source | `C:\Users\NEILG\Desktop\jarvis_adapter_bank\30b-general` |
| Base model | `unsloth/Qwen3-30B-A3B-bnb-4bit` |
| LoRA r / α | 32 / 64 |
| Adapter weights | `adapter_model.safetensors`, 5,140,199,640 B (~5.14 GB) — sha256 verified against `manifest.json` |
| Tarball | `N:\merges\adapter_30b_v4.tar.gz` |
| Tarball size | **4,695,239,607 B (4.37 GiB)** |
| Tarball sha256 | **`b62eb48aa89607b596eb895c28034430eb14492667cc9ca22c320a633dcee0b1`** |
| Contents | `30b-general/` — adapter_config.json, adapter_model.safetensors, chat_template.jinja, manifest.json, README.md, tokenizer.json, tokenizer_config.json, training_args.bin, train_stats.json |

---

## 1. Pod spec

| | |
|---|---|
| Template | **RunPod PyTorch 2.x** (it already ships a CUDA-matched torch — do not reinstall torch) |
| GPU | **A100 80GB** (H100 80GB also fine — faster, pricier) |
| Disk / volume | **≥ 250 GB**, 300 GB comfortable. See the budget below. |
| Wall time | **~1.5–3 h** |
| Cost | **~$5–10** |

Disk budget — why 250 GB is not paranoia:

| Item | Size |
|---|---|
| adapter tar + extracted | ~10 GB |
| HF cache: fp16 base materialised for the merge | ~61 GB |
| `merged_fp16_30b_v4/` | ~61 GB |
| `jarvis-brain-v4-30b-f16.gguf` | ~61 GB |
| `jarvis-brain-v4-30b-Q4_K_M.gguf` | ~18 GB |
| **total peak** | **~211 GB** |

> ### 🛑 When you are done: **TERMINATE** the pod, not **Stop**.
> A *stopped* pod keeps billing for its disk (a 300 GB volume bills around the
> clock). Only **Terminate** ends the charges. Do not terminate until §5 has
> verified the sha256 of the file on your box.

---

## 2. Get the adapter to the pod (Google Drive)

GitHub is not an option: 4.37 GiB blows past both the 100 MB repo file limit and
the 2 GB release-asset cap.

### 2a. Operator: upload to Drive (you do this by hand, once)

1. Open Google Drive — the desktop client or drive.google.com, either is fine.
   Uploads are resumable, so a home connection dropping mid-transfer is survivable.
2. Drag in:
   ```
   N:\merges\adapter_30b_v4.tar.gz
   ```
3. When it finishes: right-click the file → **Share** → under *General access*
   pick **"Anyone with the link"** → **Copy link**.
4. The link looks like:
   ```
   https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456/view?usp=sharing
                                   ^-------------- FILE_ID --------------^
   ```
   The **FILE_ID** is the long token between `/d/` and `/view`.

> **`<FILE_ID>` placeholder:** every command below that needs it is written with a
> literal `<FILE_ID>`. **Replace `<FILE_ID>` with the real token after you upload.**
> Nothing else in this runbook changes.

Nobody but you touches your Google account — no credentials, no OAuth, no
programmatic upload. The pod only ever does an anonymous public download.

### 2b. Pod bootstrap — single paste

Paste this whole block into the pod's terminal (ideally inside `tmux` so a
dropped browser tab doesn't kill it):

```bash
set -e
cd /workspace

# --- fetch the adapter from Drive -------------------------------------------
pip install -q gdown
gdown <FILE_ID> -O adapter_30b_v4.tar.gz
#   gdown handles Drive's large-file "can't scan for viruses" confirm token
#   itself. This is a datacenter-speed pull (~1-3 min) so one shot is fine.
#   If gdown balks at the bare ID, use the fuzzy URL form instead:
#   gdown --fuzzy "https://drive.google.com/file/d/<FILE_ID>/view?usp=sharing" -O adapter_30b_v4.tar.gz

# --- verify the transfer (do not skip) ---------------------------------------
echo "b62eb48aa89607b596eb895c28034430eb14492667cc9ca22c320a633dcee0b1  adapter_30b_v4.tar.gz" \
  | sha256sum -c -
#   must print: adapter_30b_v4.tar.gz: OK
#   if it prints FAILED, the download truncated -> delete it and re-run gdown.

# --- unpack -> /workspace/30b-general ----------------------------------------
tar -xzf adapter_30b_v4.tar.gz
ls -la /workspace/30b-general        # expect 9 files, safetensors ~5.14 GB

# --- deps ---------------------------------------------------------------------
# Pin the exact stack that trained this adapter (peft 0.19.1 wrote it).
# torch is deliberately NOT installed: the pod image already has a CUDA-matched
# build, and the constraints file below stops pip dragging it up or down.
python -c "import torch; print('torch=='+torch.__version__)" > /workspace/torch.constraints
cat /workspace/torch.constraints
pip install -c /workspace/torch.constraints \
  unsloth==2026.7.2 unsloth_zoo==2026.7.2 \
  transformers==5.5.0 peft==0.19.1 bitsandbytes==0.49.2 accelerate==1.14.0 \
  trl==0.24.0 datasets==4.3.0 \
  huggingface_hub==1.23.0 hf_transfer==0.1.9 safetensors==0.8.0 \
  tokenizers==0.22.2 sentencepiece==0.2.2 protobuf==7.35.1 numpy==2.5.1
export HF_HUB_ENABLE_HF_TRANSFER=1

nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
df -h /workspace | tail -1          # want ≥ 250 GB available
```

> If the pinned install fights the pod image for some reason, the fallback is a
> plain `pip install unsloth` — it still takes the MoE-safe code path. The pins
> only remove the risk of a version drifting away from what wrote the adapter.

---

## 3. Merge (MoE-safe) — the step that needs the rented box

`merge_adapter.py` lives in the repo at `training/merge/merge_adapter.py` (also
`Desktop\runpod_30b\merge_adapter.py`). Rather than transfer it, just write it on
the pod — paste this heredoc:

```bash
cat > /workspace/merge_adapter.py <<'PYEOF'
"""Merge the trained QLoRA adapter into the fp16 base and save a full model.

Uses Unsloth's `save_pretrained_merged(..., save_method="merged_16bit")`.
This is deliberate and NOT interchangeable with a plain PEFT merge or
`convert_lora_to_gguf.py`: neither of those can map Unsloth's fused MoE expert
LoRA (`mlp.experts.*`), and silently dropping the expert tensors is exactly
how the v2 export was corrupted.
"""
from __future__ import annotations

import argparse
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _resolve(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else HERE / q


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", required=True, help="trained adapter dir")
    ap.add_argument("--out", required=True, help="output dir for the merged fp16 model")
    ap.add_argument("--max-seq-length", type=int, default=4096)
    args = ap.parse_args()

    adapter = _resolve(args.adapter)
    out = _resolve(args.out)
    if not (adapter / "adapter_model.safetensors").is_file():
        raise FileNotFoundError(f"no adapter_model.safetensors in {adapter}")

    from unsloth import FastLanguageModel

    # load_in_4bit=False -> fp16 base is materialized; this is the RAM-hungry step.
    # Passing the ADAPTER dir means Unsloth resolves the base from
    # adapter_config.json and attaches the LoRA (incl. the fused MoE experts).
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=str(adapter),
        max_seq_length=args.max_seq_length,
        dtype=None,
        load_in_4bit=False,
    )
    print(f"[merge] loaded fp16 base + adapter from {adapter}")
    model.save_pretrained_merged(str(out), tokenizer, save_method="merged_16bit")
    print(f"[merge] merged model written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYEOF
```

Run it:

```bash
cd /workspace
python merge_adapter.py --adapter /workspace/30b-general --out merged_fp16_30b_v4
```

`load_in_4bit=False` is the whole reason this needs a rented box: it materialises
the **~61 GB fp16 base** in RAM. The 32 GB home box cannot do this — that's the
constraint this pod exists to work around, not an arbitrary preference.

Expect ~20–40 min including the base download. Then:

```bash
du -sh merged_fp16_30b_v4          # expect ~61 GB
ls merged_fp16_30b_v4
```

### 3.1 🛑 Verify the experts survived (hard gate — do not skip)

```bash
python - <<'PYEOF'
import glob, json, os
d = "merged_fp16_30b_v4"
idx = os.path.join(d, "model.safetensors.index.json")
if os.path.exists(idx):
    keys = list(json.load(open(idx))["weight_map"])
else:
    from safetensors import safe_open
    keys = [k for f in sorted(glob.glob(os.path.join(d, "*.safetensors")))
            for k in safe_open(f, "pt").keys()]
experts = [k for k in keys if ".mlp.experts." in k]
layers = {k.split(".layers.")[1].split(".")[0] for k in experts}
print(f"total tensors  : {len(keys)}")
print(f"expert tensors : {len(experts)}  across {len(layers)} layers")
assert experts, ("NO mlp.experts.* TENSORS IN THE MERGED MODEL.\n"
                 "The merge dropped the MoE experts — this is the v2 corruption.\n"
                 "STOP. Do not quantize, do not download, do not register.")
print("EXPERTS-OK")
PYEOF
```

Must print `EXPERTS-OK` with a **non-zero** expert-tensor count spread across all
layers. **Record the count in the report.** If it asserts, stop here — quantizing
a broken merge just wastes another hour and produces a model that fails eval in
confusing ways.

---

## 4. GGUF + quantize on the pod (ship 18 GB, not 61 GB)

Do the quantization **here**, not at home. Pulling 61 GB over a home connection to
quantize locally wastes hours for an identical result.

```bash
cd /workspace
git clone --depth 1 https://github.com/ggml-org/llama.cpp
pip install -r llama.cpp/requirements/requirements-convert_hf_to_gguf.txt

# fp16 GGUF (~61 GB, ~20-30 min)
python llama.cpp/convert_hf_to_gguf.py merged_fp16_30b_v4 \
    --outfile jarvis-brain-v4-30b-f16.gguf --outtype f16

# build the quantizer
cmake -B llama.cpp/build llama.cpp
cmake --build llama.cpp/build --config Release -j --target llama-quantize

# quantize to Q4_K_M (~18 GB, ~15-25 min)
llama.cpp/build/bin/llama-quantize \
    jarvis-brain-v4-30b-f16.gguf \
    jarvis-brain-v4-30b-Q4_K_M.gguf Q4_K_M

ls -l jarvis-brain-v4-30b-Q4_K_M.gguf      # expect ~18 GB
sha256sum jarvis-brain-v4-30b-Q4_K_M.gguf  # ***RECORD THIS*** — needed in §5
```

Copy that sha256 somewhere off the pod **now**. Once the pod is terminated it is
gone, and without it you cannot prove the 18 GB download landed intact.

---

## 5. Bring it home + verify, THEN terminate

Target: `C:\Users\NEILG\Desktop\brain_v4_30b\jarvis-brain-v4-30b-Q4_K_M.gguf`

### Primary: `runpodctl` (no credentials, datacenter → home, one hop)

On the pod:
```bash
runpodctl send jarvis-brain-v4-30b-Q4_K_M.gguf
# prints a one-time code like: 1234-word-word-word
```

On the Windows box (install once from https://github.com/runpod/runpodctl/releases,
or `scoop install runpodctl`):
```powershell
New-Item -ItemType Directory -Force C:\Users\NEILG\Desktop\brain_v4_30b
Set-Location C:\Users\NEILG\Desktop\brain_v4_30b
runpodctl receive <one-time-code>
```

### Fallback if the transfer drops: Drive again, other direction

`runpodctl send` has no resume — a drop means starting the 18 GB over. If your
connection can't hold it, upload from the pod to your own Drive instead and pull
it with the browser (which *does* resume). That requires authenticating a tool
like `rclone` against your Google account **yourself, on the pod** —
`rclone config`, your browser, your credentials. Do not paste account credentials
anywhere else, and remember they live on a rented machine: `rclone config delete`
before terminating.

### Verify before terminating

```powershell
Get-FileHash -Algorithm SHA256 C:\Users\NEILG\Desktop\brain_v4_30b\jarvis-brain-v4-30b-Q4_K_M.gguf
```

Must equal the `sha256sum` recorded in §4. Byte size should be ~18 GB.

> ✅ **Only now: RunPod console → the pod → TERMINATE.** Not Stop. Terminate.
> Confirm the pod disappears from the list; a lingering stopped pod bills disk
> indefinitely.

---

## 6. Register on the box — NEW tag only

```powershell
Copy-Item C:\Users\NEILG\Desktop\Jarvis\training\eval\Modelfile.brain-v3 `
          C:\Users\NEILG\Desktop\brain_v4_30b\Modelfile
```

Edit one line in `C:\Users\NEILG\Desktop\brain_v4_30b\Modelfile`:

```diff
- FROM ./jarvis-brain-v3-Q4_K_M.gguf
+ FROM ./jarvis-brain-v4-30b-Q4_K_M.gguf
```

Everything else in that Modelfile stays **verbatim** — the qwen3 `TEMPLATE`, the
`PARAMETER stop <|im_start|>` / `<|im_end|>` lines, and the sampling params. Those
stop tokens are the fix for the v2 bare-Modelfile runaway-loop bug; a Modelfile
without them produces a model that never shuts up.

```powershell
Set-Location C:\Users\NEILG\Desktop\brain_v4_30b
ollama create jarvis-brain-v4-30b -f Modelfile
ollama list | Select-String jarvis-brain
```

**This creates a new tag and nothing else.** The live brain is untouched — no
`.env` edit, no `OLLAMA_MODEL` change, no supervisor restart. Promotion is a
separate, manual decision after eval.

Smoke test (optional, ~1 min):
```powershell
ollama run jarvis-brain-v4-30b "Say hello in one short sentence."
```
A clean one-liner that *stops* = template and stop tokens are wired right.

---

## 7. Fallback: re-train from scratch on the pod

Only if the banked adapter is ever distrusted (checksum fails, or eval suggests
the training run itself was bad). This is the slow, expensive path — **the primary
path is ship-the-adapter above.**

`Desktop\runpod_30b\run_on_runpod.sh` does preflight → deps → base prefetch →
full 30B QLoRA train → merge, in one idempotent command:

```bash
bash run_on_runpod.sh              # train + merge
SKIP_MERGE=1 bash run_on_runpod.sh # adapter only
```

It stages markers in `.state/` so a re-run after a disconnect resumes rather than
restarts, and it checksums `train_v4_big.jsonl` before spending GPU time. The
whole directory (`train.py`, `queue_30b_general.yaml`, `train_v4_big.jsonl`,
`requirements.txt`) must be uploaded to the pod for this path. Budget ~12–15 h of
A100 time on top of everything in §4–6.

---

## Checklist

- [ ] `N:\merges\adapter_30b_v4.tar.gz` uploaded to Drive, link set to "anyone with the link"
- [ ] `<FILE_ID>` extracted and substituted into §2b
- [ ] Pod: A100 80GB, ≥250 GB disk, PyTorch template
- [ ] §2b tar sha256 check printed `OK`
- [ ] §3.1 printed `EXPERTS-OK`, non-zero expert count recorded
- [ ] §4 Q4_K_M sha256 recorded **off the pod**
- [ ] §5 `Get-FileHash` on the box matches
- [ ] **Pod TERMINATED** (not stopped)
- [ ] §6 `ollama list` shows `jarvis-brain-v4-30b`; live brain unchanged
