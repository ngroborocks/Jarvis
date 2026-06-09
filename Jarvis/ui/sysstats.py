"""
System stats for the overlay HUD (top-left green readout): GPU temp, VRAM used,
active model, current phase.

Best-effort and crash-proof: if nvidia-smi is missing or fails, every GPU field
comes back None and the overlay shows "n/a" — the rest of the HUD still renders.
This module is only imported by the overlay process, never by the voice stack.
"""

import os
import subprocess

# Cached so the overlay can call gpu_stats() every frame but only shell out
# occasionally (nvidia-smi takes ~50-150ms; we don't want that per frame).
_POLL_INTERVAL_S = 2.0
_last_poll = 0.0
_last_gpu = {"gpu_temp": None, "vram_used_mb": None, "vram_total_mb": None}


def gpu_stats(now: float, gpu_index: int = 0) -> dict:
    """
    Return {gpu_temp, vram_used_mb, vram_total_mb} for the given card.
    Polls nvidia-smi at most every _POLL_INTERVAL_S; returns the cached value
    in between. All-None on any failure (no GPU / no driver / parse error).
    """
    global _last_poll, _last_gpu
    if now - _last_poll < _POLL_INTERVAL_S:
        return dict(_last_gpu)
    _last_poll = now
    try:
        out = subprocess.check_output(
            ["nvidia-smi",
             "--query-gpu=temperature.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits", "-i", str(gpu_index)],
            text=True, stderr=subprocess.DEVNULL, timeout=3,
        )
        temp, used, total = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        _last_gpu = {
            "gpu_temp": int(temp),
            "vram_used_mb": int(used),
            "vram_total_mb": int(total),
        }
    except Exception:
        _last_gpu = {"gpu_temp": None, "vram_used_mb": None, "vram_total_mb": None}
    return dict(_last_gpu)


def active_model() -> str:
    """Best-effort: the Ollama model Jarvis talks to. Reads OLLAMA_MODEL or the
    project default; never shells out (keeps the HUD cheap)."""
    return os.getenv("OLLAMA_MODEL", "llama3.1:8b")


def current_phase() -> str:
    """The phase label shown in the HUD. Overridable via env for demos."""
    return os.getenv("JARVIS_PHASE", "Phase 5")
