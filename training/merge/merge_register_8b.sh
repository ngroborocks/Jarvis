#!/usr/bin/env bash
# merge_register_8b.sh — on-box merge + register of a v4 8B QLoRA specialist as
# an Ollama tag. Proven on domainA (2026-07-24). Run one domain at a time.
#
# Pipeline (each step MoE-safe / stop-token-preserving):
#   1. Unsloth merged_16bit  : adapter -> fp16 model dir   (merge_adapter.py)
#   2. llama.cpp convert      : fp16 dir -> f16 GGUF        (convert_hf_to_gguf.py)
#   3. llama-quantize         : f16 GGUF -> Q4_K_M GGUF
#   4. ollama create          : Q4_K_M GGUF -> tag, TEMPLATE+stops from brain-v3
#   5. smoke test             : one short generation must terminate on <|im_end|>
#   6. cleanup                : delete fp16 dir + f16 GGUF, keep Q4_K_M GGUF
#
# WHY the GGUF path and not Ollama native safetensors import:
#   Ollama 0.30.6 rejects Qwen3ForCausalLM ("unsupported architecture") on
#   `ollama create --quantize`, so we use the documented llama.cpp fallback.
#   The Q4_K_M GGUF is imported directly (no --quantize on create).
#
# MoE note: 8B is dense, but we deliberately use the SAME Unsloth merged_16bit
#   path as the 30B (never a PEFT / convert_lora_to_gguf merge — that drops the
#   fused MoE experts, the v2 corruption).
#
# Usage:  bash merge_register_8b.sh A|B|C
set -euo pipefail

X="${1:?usage: merge_register_8b.sh A|B|C}"
BANK="C:/Users/NEILG/Desktop/jarvis_adapter_bank/8b-domain${X}"
MERGE_PY="C:/Users/NEILG/Desktop/runpod_30b/merge_adapter.py"
VENV_PY="C:/Users/NEILG/Desktop/Jarvis/training/.venv/Scripts/python.exe"
LLAMACPP="C:/Users/NEILG/Desktop/llama.cpp"
QUANT="N:/merges/llamacpp_bin/llama-quantize.exe"
HERE="C:/Users/NEILG/Desktop/Jarvis/training/merge"

FP16_DIR="N:/merges/merged_fp16_8b_domain${X}"
F16_GGUF="N:/merges/gguf/jarvis-brain-v4-8b-domain${X}-f16.gguf"
Q4_GGUF="N:/merges/gguf/jarvis-brain-v4-8b-domain${X}-Q4_K_M.gguf"
TAG="jarvis-brain-v4-8b-domain${X}"
MODELFILE="${HERE}/Modelfile.brain-v4-8b-domain${X}"

mkdir -p N:/merges/gguf

echo "[1/6] merge -> fp16 ($FP16_DIR)"
"$VENV_PY" "$MERGE_PY" --adapter "$BANK" --out "$FP16_DIR"

echo "[2/6] convert -> f16 GGUF"
( cd "$LLAMACPP" && "$VENV_PY" convert_hf_to_gguf.py "$FP16_DIR" --outfile "$F16_GGUF" --outtype f16 )

echo "[3/6] quantize -> Q4_K_M"
"$QUANT" "$F16_GGUF" "$Q4_GGUF" Q4_K_M

echo "[4/6] ollama create $TAG (Q4_K_M GGUF, no --quantize)"
( cd "$HERE" && ollama create "$TAG" -f "$MODELFILE" )

echo "[5/6] smoke test (must terminate cleanly)"
timeout 120 ollama run "$TAG" "Reply in one short sentence: what are you?"

echo "[6/6] sha256 + cleanup fp16 intermediates (keep Q4_K_M)"
sha256sum "$Q4_GGUF"
rm -rf "$FP16_DIR"
rm -f "$F16_GGUF"
echo "DONE domain${X}: registered $TAG"
