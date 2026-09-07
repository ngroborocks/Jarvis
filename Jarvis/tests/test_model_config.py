"""
Model-config tests (Task 1) — config RESOLUTION, not a live GPU load (there is
no 5090/4070 Ti in this sandbox). Confirms the single swappable block resolves
to a 14B-class 4-bit main brain on device 0 with a VRAM cap leaving headroom,
support models on device 1, and that swapping the model is one env/edit. Run:
    python -m tests.test_model_config
"""

import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dispatch import model_config as mc

# Determinism: a live .env may export OLLAMA_MODEL (the user's current pick). The
# config DEFAULT is what we assert here, so resolve the block with that override
# cleared. (test_single_edit_swap_via_env separately proves the override works.)
os.environ.pop("OLLAMA_MODEL", None)
importlib.reload(mc)


def test_main_brain_placement_and_quant():
    assert mc.MAIN_BRAIN.cuda_device == 0, "main brain must be on device 0 (5090)"
    assert mc.MAIN_BRAIN.model.lower() == "qwen3:14b", "main brain must be qwen3:14b"
    assert mc.MAIN_BRAIN.quantization == "q4_K_M"          # Ollama serves it 4-bit
    print("ok  main brain: qwen3:14b @ q4_K_M, device 0")


def test_thinking_off_by_default_with_per_request_flag():
    assert mc.MAIN_BRAIN.default_thinking is False, "thinking must default OFF"
    # Per-request flag: explicit wins, else the (OFF) default.
    assert mc.MAIN_BRAIN.resolve_thinking(None) is False
    assert mc.MAIN_BRAIN.resolve_thinking(True) is True
    assert mc.MAIN_BRAIN.resolve_thinking(False) is False
    assert mc.summary()["main_brain"]["default_thinking"] is False
    print("ok  thinking OFF by default; per-request flag overrides")


def test_vram_cap_leaves_headroom():
    m = mc.MAIN_BRAIN
    assert m.vram_budget_mb > 0 and m.kv_cache_headroom_mb > 0
    assert m.reserved_user_mb > 0, "must reserve VRAM for the user's other GPU use"
    total = m.vram_budget_mb + m.kv_cache_headroom_mb + m.reserved_user_mb
    assert total < 32000, "budget+KV+reserved must stay under the 5090's 32 GB"
    assert m.ollama_options()["num_ctx"] == m.context_tokens
    daemon = m.env_for_daemon()
    assert daemon["CUDA_VISIBLE_DEVICES"] == "0"           # pin to the 5090
    assert int(daemon["OLLAMA_GPU_OVERHEAD"]) > 0          # reserves headroom
    print("ok  VRAM cap leaves KV-cache + user-reserved headroom under 32 GB")


def test_support_models_on_device_1():
    for key in ("stt", "tts", "embeddings"):
        assert mc.SUPPORT[key].cuda_device == 1, f"{key} must be on device 1"
    assert mc.SUPPORT["stt"].kind == "whisper"
    assert mc.SUPPORT["tts"].kind == "tts"
    assert mc.SUPPORT["embeddings"].kind == "ollama-embed"
    print("ok  STT/TTS/embeddings pinned to device 1 (4070 Ti)")


def test_router_stub_off_and_not_trained():
    assert mc.ROUTER_STUB.enabled is False, "router stub must be OFF by default"
    assert mc.ROUTER_STUB.cuda_device == 1
    print("ok  1B router stub available on device 1 but DISABLED (no training)")


def test_micro_tier_off_and_unwired():
    # qwen3:1.7b micro-tier candidate: registered, experimental, OFF by default,
    # and never the main brain. Nothing in the app reads MICRO_TIER.
    assert mc.MICRO_TIER.enabled is False, "micro tier must be OFF by default"
    assert mc.MICRO_TIER.kind == "micro"
    assert mc.MICRO_TIER.model == "qwen3:1.7b"
    assert mc.MICRO_TIER.model != mc.MAIN_BRAIN.model
    assert mc.MODEL_ID == mc.MAIN_BRAIN.model            # provenance unaffected
    s = mc.summary()["micro_tier"]
    assert s["enabled"] is False and s["experimental"] is True
    print("ok  qwen3:1.7b micro tier registered, experimental, DISABLED, unwired")


def test_single_edit_swap_via_env():
    # Swapping the main model is one change (here via the env the block reads).
    os.environ["OLLAMA_MODEL"] = "qwen2.5:32b-instruct-q4_K_M"
    try:
        importlib.reload(mc)
        assert mc.MAIN_BRAIN.model == "qwen2.5:32b-instruct-q4_K_M"
        assert mc.MODEL_ID == mc.MAIN_BRAIN.model          # provenance follows
    finally:
        os.environ.pop("OLLAMA_MODEL", None)
        importlib.reload(mc)
    assert "14b" in mc.MAIN_BRAIN.model.lower()            # back to default
    print("ok  main brain swappable in one edit; MODEL_ID tracks it")


def test_summary_shape():
    s = mc.summary()
    assert s["main_brain"]["cuda_device"] == 0
    assert set(s["support"]) == {"stt", "tts", "embeddings"}
    print("ok  summary() exposes the resolved config for checks/logs")


_TESTS = [
    test_main_brain_placement_and_quant,
    test_thinking_off_by_default_with_per_request_flag,
    test_vram_cap_leaves_headroom,
    test_support_models_on_device_1,
    test_router_stub_off_and_not_trained,
    test_micro_tier_off_and_unwired,
    test_single_edit_swap_via_env,
    test_summary_shape,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} MODEL-CONFIG TESTS PASSED")
