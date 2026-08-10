# REGISTER_B — jarvis-brain-v4-8b-domainB

**Registered:** 2026-07-24 · on-box (RTX 5090 host) · Ollama 0.30.6

| Field | Value |
|---|---|
| Ollama tag | `jarvis-brain-v4-8b-domainB:latest` (id `7b4350fe9936`, 5.0 GB) |
| Domain | B = files / notes / data (full behavior mix action/clarify/honest_failure) |
| Base model | `unsloth/Qwen3-8B-unsloth-bnb-4bit` (dense) |
| Adapter source | `C:\Users\NEILG\Desktop\jarvis_adapter_bank\8b-domainB` |
| Adapter sha256 (`adapter_model.safetensors`) | `e5387f7117135734762db4a861d4ecbfc244cd108ae9217e00a521cbc8efffba` (matches manifest) |
| Modelfile | `training/merge/Modelfile.brain-v4-8b-domainB` (TEMPLATE + `<\|im_start\|>`/`<\|im_end\|>` stops + sampling VERBATIM from `Modelfile.brain-v3`) |
| Merge method | Unsloth `merged_16bit` via `runpod_30b/merge_adapter.py` (MoE-safe; final_loss 0.5530) |
| Quant method | **llama.cpp GGUF fallback** — `convert_hf_to_gguf.py` → f16 → `llama-quantize Q4_K_M` (same reason as A: Ollama 0.30.6 rejects `Qwen3ForCausalLM` native import) |
| Output GGUF sha256 (Q4_K_M) | `1c75ea2997c493cdb6426727b3c0a4dba263bb42461f86c8c39e7c8058c66943` |
| GGUF kept at | `N:\merges\gguf\jarvis-brain-v4-8b-domainB-Q4_K_M.gguf` (5.03 GB) |

## Smoke result — PASS

```
$ ollama run jarvis-brain-v4-8b-domainB "Reply in one short sentence: what are you?"
I am an AI assistant designed to help with a wide range of tasks, from answering
questions and providing explanations to creative writing and problem-solving.
```

Single clean sentence, terminated on its own. **No runaway loop** — `<|im_end|>`
stop honored. Exit 0.

## Note — clean re-merge

The first B merge attempt collided with a leftover process from a killed
background wrapper run (two writers into the same `merged_fp16_8b_domainB` dir →
`No such file model-00004-of-00004.safetensors`). The dir was deleted and B was
re-merged cleanly with no concurrent writer before converting. All heavy Unsloth
steps are now run in the foreground for this reason (background jobs were being
killed mid-run under memory pressure).

## Reproduce

```bash
bash training/merge/merge_register_8b.sh B
```
