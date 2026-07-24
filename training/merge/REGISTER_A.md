# REGISTER_A — jarvis-brain-v4-8b-domainA

**Registered:** 2026-07-24 · on-box (RTX 5090 host) · Ollama 0.30.6

| Field | Value |
|---|---|
| Ollama tag | `jarvis-brain-v4-8b-domainA:latest` (id `f1e6328ebd88`, 5.0 GB) |
| Domain | A = system / apps / desktop control (full behavior mix action/clarify/honest_failure) |
| Base model | `unsloth/Qwen3-8B-unsloth-bnb-4bit` (dense) |
| Adapter source | `C:\Users\NEILG\Desktop\jarvis_adapter_bank\8b-domainA` |
| Adapter sha256 (`adapter_model.safetensors`) | `eab0481a810390c1d870e8e208b584bd06dc4d692495d9a3a683d964bad4481b` (matches manifest) |
| Modelfile | `training/merge/Modelfile.brain-v4-8b-domainA` (TEMPLATE + `<\|im_start\|>`/`<\|im_end\|>` stops + sampling copied VERBATIM from `Modelfile.brain-v3`) |
| Merge method | Unsloth `save_pretrained_merged(..., "merged_16bit")` via `runpod_30b/merge_adapter.py` (MoE-safe path; final_loss 0.6628) |
| Quant method | **llama.cpp GGUF fallback** — `convert_hf_to_gguf.py` → f16 GGUF → `llama-quantize Q4_K_M` |
| Output GGUF sha256 (Q4_K_M) | `2b35524acef9c2f2e6642558230f5c1ea148fb50789c41a1f4b1897f740568a8` |
| GGUF kept at | `N:\merges\gguf\jarvis-brain-v4-8b-domainA-Q4_K_M.gguf` (5.03 GB) |

## Why the fallback quant method (not native import)

`ollama create --quantize q4_K_M` FROM the merged safetensors dir failed with
`Error: unsupported architecture "Qwen3ForCausalLM"` — Ollama 0.30.6 cannot
native-import Qwen3 dense safetensors. Used the documented contingency: a
prebuilt CPU `llama-quantize.exe` (release b10107) + the repo's
`convert_hf_to_gguf.py` (pure Python, run in the training venv). The Q4_K_M GGUF
is imported directly by `ollama create` (no `--quantize`). The v3 30B was
GGUF-quantized the same way (`MERGE_V3_RUNBOOK.md §1`).

## Smoke result — PASS

```
$ ollama run jarvis-brain-v4-8b-domainA "Reply in one short sentence: what are you?"
I'm a large language model designed to answer questions, provide information, and engage in conversation.
```

Single clean sentence, generation terminated on its own in ~5.5 s. **No runaway
loop** — the `<|im_end|>` stop token is honored (the v2 bare-Modelfile bug does
not recur). Exit 0.

## Reproduce

```bash
bash training/merge/merge_register_8b.sh A
```
(Requires the llama.cpp clone at `Desktop\llama.cpp` and
`N:\merges\llamacpp_bin\llama-quantize.exe` — see `MERGE_V4_REPORT.md §tooling`.)
