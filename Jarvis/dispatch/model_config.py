"""
Model configuration — the SINGLE swappable block (Task 1).

Goal: put a 14B-class instruct model on main-brain duty at 4-bit on the 5090
(CUDA device 0) with a VRAM cap that leaves headroom for the KV cache and for
the user's own GPU use; run the support models (STT / TTS / embeddings) on the
4070 Ti (CUDA device 1). Swapping to a larger main brain later is ONE edit to
`MAIN_BRAIN` below.

This module does NOT load any model and does NOT edit brain/llm.py. It is the
declarative source of truth; every value is overridable by env so the existing
config-driven paths line up:

  - brain/llm.py already reads `OLLAMA_MODEL` — set it to `MAIN_BRAIN.model` (the
    default here) and the existing brain loads the 14B with no code change.
  - Ollama is one daemon pinned to a card via `CUDA_VISIBLE_DEVICES` BEFORE
    `ollama serve` (see launcher.print_llm_pinning). MAIN_BRAIN.cuda_device is the
    card to pin it to (the 5090 = biggest = device 0 per launcher.assign_roles).
  - The torch-based voice stack pins per-stack via JARVIS_STT_DEVICE /
    JARVIS_TTS_DEVICE (voice/gpu.py). SUPPORT[...].cuda_device is the intended
    card (the 4070 Ti = device 1).

VRAM math (5090, 32 GB): a 14B q4_K_M weighs ~9 GB; `vram_budget_mb` caps what
the model+context may use, `kv_cache_headroom_mb` is left for the KV cache as
context grows, and `reserved_user_mb` is kept free for the user's other GPU work.
budget + headroom + reserved should stay comfortably under the card's 32 GB.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ModelSpec:
    """Main-brain model placement + memory budget. One edit swaps the model."""
    model: str                      # Ollama tag (must be a 4-bit/quantized build)
    quantization: str               # e.g. "q4_K_M" (4-bit)
    cuda_device: int                # which CUDA card (0 = 5090)
    vram_budget_mb: int             # cap on weights+context VRAM for this model
    kv_cache_headroom_mb: int       # left free for the KV cache as context grows
    reserved_user_mb: int           # kept free for the user's other GPU use
    context_tokens: int             # num_ctx — bounds KV-cache size
    default_thinking: bool = False  # qwen3 thinking mode OFF by default (fast
                                    # routing/chat); the dispatcher flips it ON
                                    # per-request only for complex reasoning.

    def ollama_options(self) -> dict:
        """Per-request Ollama options that bound context (and thus KV cache)."""
        return {"num_ctx": self.context_tokens}

    def resolve_thinking(self, request_thinking: bool | None) -> bool:
        """Per-request thinking decision: explicit request wins, else the
        config default (False). The router passes the result as ollama.chat's
        `think=` arg; qwen3 also honours a `/no_think` system directive as a
        version-independent fallback (see router._ollama_chat)."""
        return self.default_thinking if request_thinking is None else bool(request_thinking)

    def env_for_daemon(self) -> dict:
        """Env to set BEFORE `ollama serve` so the daemon lands on this card and
        reserves headroom. (Documented levers — applied by ops, not by import.)"""
        return {
            # Pin the Ollama daemon to the main-brain card.
            "CUDA_VISIBLE_DEVICES": str(self.cuda_device),
            # Reserve VRAM Ollama won't allocate, leaving room for the user.
            "OLLAMA_GPU_OVERHEAD": str(self.reserved_user_mb * 1024 * 1024),
        }


@dataclass(frozen=True)
class SupportSpec:
    """A support model pinned to the support card (device 1)."""
    model: str
    kind: str                       # "whisper" | "tts" | "ollama-embed" | "router" | "micro"
    cuda_device: int
    device_env: str = ""            # env var the existing code reads for placement
    enabled: bool = True


# --- THE SWAPPABLE BLOCK -----------------------------------------------------
# Change MAIN_BRAIN.model (or set OLLAMA_MODEL) to move to a bigger model later;
# nothing else needs editing. Default: qwen3:14b (Ollama serves it 4-bit/Q4_K_M)
# with THINKING OFF — fast, no reasoning preamble for routing and simple chat.
# The dispatcher turns thinking ON per-request only for complex smart-lane work.
MAIN_BRAIN = ModelSpec(
    model=os.getenv("OLLAMA_MODEL", "qwen3:14b"),
    quantization=os.getenv("JARVIS_MAIN_QUANT", "q4_K_M"),
    cuda_device=int(os.getenv("JARVIS_MAIN_DEVICE", "0")),          # 5090
    vram_budget_mb=int(os.getenv("JARVIS_MAIN_VRAM_MB", "20000")),  # ~20 GB cap
    kv_cache_headroom_mb=int(os.getenv("JARVIS_MAIN_KV_MB", "6000")),
    reserved_user_mb=int(os.getenv("JARVIS_MAIN_RESERVED_MB", "4000")),
    context_tokens=int(os.getenv("JARVIS_MAIN_CTX", "8192")),
    default_thinking=os.getenv("JARVIS_MAIN_THINKING", "0").strip().lower()
    in ("1", "on", "true", "yes"),                                  # default OFF
)

# Support models on the 4070 Ti (device 1).
SUPPORT: dict[str, SupportSpec] = {
    "stt": SupportSpec(
        model=os.getenv("JARVIS_STT_MODEL", "large-v3-turbo"),
        kind="whisper", cuda_device=1, device_env="JARVIS_STT_DEVICE"),
    "tts": SupportSpec(
        model=os.getenv("JARVIS_TTS_MODEL", "kokoro"),
        kind="tts", cuda_device=1, device_env="JARVIS_TTS_DEVICE"),
    "embeddings": SupportSpec(
        model=os.getenv("JARVIS_EMBED_MODEL", "nomic-embed-text"),
        kind="ollama-embed", cuda_device=1, device_env="JARVIS_EMBED_DEVICE"),
}

# Optional first-pass router stub: the existing small model kept available on the
# support card. DISABLED by default and NOT fine-tuned (no training on this
# branch). Flip JARVIS_ROUTER_STUB=1 to make it available later.
ROUTER_STUB = SupportSpec(
    model=os.getenv("JARVIS_ROUTER_MODEL", "llama3.2:1b"),
    kind="router", cuda_device=1, device_env="JARVIS_ROUTER_DEVICE",
    enabled=os.getenv("JARVIS_ROUTER_STUB", "0").strip().lower()
    in ("1", "on", "true", "yes"))

# EXPERIMENTAL micro-tier candidate (registered 2026-09-07): qwen3:1.7b, Ollama
# digest 8f68893c685c, 1.4 GB Q4_K_M, tools + thinking. A bake-off candidate for
# the smallest-model-that-can-route question (training/eval/run_eval.py); it is
# NOT wired into live routing anywhere — nothing reads MICRO_TIER except
# summary() and the tests. Flip JARVIS_MICRO_TIER=1 only to expose it to a
# future experiment; default OFF keeps today's behaviour byte-for-byte.
MICRO_TIER = SupportSpec(
    model=os.getenv("JARVIS_MICRO_MODEL", "qwen3:1.7b"),
    kind="micro", cuda_device=1, device_env="JARVIS_MICRO_DEVICE",
    enabled=os.getenv("JARVIS_MICRO_TIER", "0").strip().lower()
    in ("1", "on", "true", "yes"))

# The model id stamped into every dispatch_log record (training-data provenance).
MODEL_ID = MAIN_BRAIN.model


def summary() -> dict:
    """Flat, serialisable view of the resolved config — for logs and the checks."""
    return {
        "main_brain": {
            "model": MAIN_BRAIN.model,
            "quantization": MAIN_BRAIN.quantization,
            "cuda_device": MAIN_BRAIN.cuda_device,
            "vram_budget_mb": MAIN_BRAIN.vram_budget_mb,
            "kv_cache_headroom_mb": MAIN_BRAIN.kv_cache_headroom_mb,
            "reserved_user_mb": MAIN_BRAIN.reserved_user_mb,
            "context_tokens": MAIN_BRAIN.context_tokens,
            "default_thinking": MAIN_BRAIN.default_thinking,
        },
        "support": {k: {"model": s.model, "kind": s.kind,
                        "cuda_device": s.cuda_device, "enabled": s.enabled}
                    for k, s in SUPPORT.items()},
        "router_stub": {"model": ROUTER_STUB.model,
                        "cuda_device": ROUTER_STUB.cuda_device,
                        "enabled": ROUTER_STUB.enabled},
        "micro_tier": {"model": MICRO_TIER.model,
                       "cuda_device": MICRO_TIER.cuda_device,
                       "enabled": MICRO_TIER.enabled,
                       "experimental": True},
    }
