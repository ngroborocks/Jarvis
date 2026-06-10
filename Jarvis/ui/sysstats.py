"""
Real system stats for the overlay HUD. Only imported by the overlay process.

Best-effort and crash-proof: missing psutil or nvidia-smi just yields None on the
affected fields ("n/a" in the HUD); nothing raises and the render loop never blocks.
"""

import os
import subprocess
import time

try:
    import psutil
    _HAVE_PSUTIL = True
except Exception:
    _HAVE_PSUTIL = False

# nvidia-smi is slow (~50-150ms); poll it on an interval and cache between frames.
_GPU_INTERVAL = 2.0
_gpu_last_poll = 0.0
_gpu_cache = {"gpu_temp": None, "vram_used_mb": None, "vram_total_mb": None}

# psutil.cpu_percent(interval=None) needs priming; first call returns 0.0.
if _HAVE_PSUTIL:
    try:
        psutil.cpu_percent(interval=None)
    except Exception:
        pass


def cpu_ram() -> dict:
    """{cpu_pct, ram_pct} from psutil, or Nones if psutil is unavailable."""
    if not _HAVE_PSUTIL:
        return {"cpu_pct": None, "ram_pct": None}
    try:
        return {"cpu_pct": round(psutil.cpu_percent(interval=None), 1),
                "ram_pct": round(psutil.virtual_memory().percent, 1)}
    except Exception:
        return {"cpu_pct": None, "ram_pct": None}


def gpu_stats(now: float, gpu_index: int = 0) -> dict:
    """{gpu_temp, vram_used_mb, vram_total_mb}; cached, all-None if no nvidia-smi."""
    global _gpu_last_poll, _gpu_cache
    if now - _gpu_last_poll < _GPU_INTERVAL:
        return dict(_gpu_cache)
    _gpu_last_poll = now
    try:
        out = subprocess.check_output(
            ["nvidia-smi",
             "--query-gpu=temperature.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits", "-i", str(gpu_index)],
            text=True, stderr=subprocess.DEVNULL, timeout=3,
        )
        temp, used, total = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        _gpu_cache = {"gpu_temp": int(temp),
                      "vram_used_mb": int(used), "vram_total_mb": int(total)}
    except Exception:
        _gpu_cache = {"gpu_temp": None, "vram_used_mb": None, "vram_total_mb": None}
    return dict(_gpu_cache)


def active_model() -> str:
    return os.getenv("OLLAMA_MODEL", "llama3.1:8b")


def location() -> str:
    return os.getenv("JARVIS_LOCATION", "ROANOKE, TX")
