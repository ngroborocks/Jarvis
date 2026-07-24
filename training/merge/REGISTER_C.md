# REGISTER_C — jarvis-brain-v4-8b-domainC

**Registered:** 2026-07-24 · on-box (RTX 5090 host) · Ollama 0.30.6

| Field | Value |
|---|---|
| Ollama tag | `jarvis-brain-v4-8b-domainC:latest` (id `a447cb64e413`, 5.0 GB) |
| Domain | C = info / web / meta / comms (full behavior mix action/clarify/honest_failure) |
| Base model | `unsloth/Qwen3-8B-unsloth-bnb-4bit` (dense) |
| Adapter source | `C:\Users\NEILG\Desktop\jarvis_adapter_bank\8b-domainC` |
| Adapter sha256 (`adapter_model.safetensors`) | `55e5aaf94c71b2f4241fb69adbf7d88d73f7f3c7b0703ed7d915f315f1c9762e` (matches manifest) |
| Modelfile | `training/merge/Modelfile.brain-v4-8b-domainC` (TEMPLATE + `<\|im_start\|>`/`<\|im_end\|>` stops + sampling VERBATIM from `Modelfile.brain-v3`) |
| Merge method | Unsloth `merged_16bit` via `runpod_30b/merge_adapter.py` (MoE-safe; final_loss 0.7690) |
| Quant method | **llama.cpp GGUF fallback** — `convert_hf_to_gguf.py` → f16 → `llama-quantize Q4_K_M` (Ollama 0.30.6 rejects `Qwen3ForCausalLM` native import) |
| Output GGUF sha256 (Q4_K_M) | `16d4bdbbb0f95d9b2142050b7f0dd68e690d3b87b3d7a9c3b8fba4e0d54f59f4` |
| GGUF kept at | `N:\merges\gguf\jarvis-brain-v4-8b-domainC-Q4_K_M.gguf` (5.03 GB) |

## Smoke result — PASS

```
$ ollama run jarvis-brain-v4-8b-domainC "Reply in one short sentence: what are you?"
I am a large language model developed by Alibaba Group, designed to assist with a
wide range of tasks and provide helpful information.
```

Single clean sentence, terminated on its own. **No runaway loop** — `<|im_end|>`
stop honored. Exit 0.

## Reproduce

```bash
bash training/merge/merge_register_8b.sh C
```
