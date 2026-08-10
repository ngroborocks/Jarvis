---
name: gpu-manager
description: Report GPU status and VRAM headroom.
tools: gpu_status
---

# GPU Manager

Read-only GPU status (temp / VRAM / load) via `gpu_status` (nvidia-smi), reused
from `tools/sysinfo.py`.

## Scope
- **Read-only here.** Assigning GPU *roles* (which card runs the LLM vs the voice
  stack) is the **launcher's** job at startup (`launcher.py` / `voice/gpu.py`),
  not a runtime tool — changing it mid-session would disrupt loaded models.
- This skill reports; it does not reassign.

## Failure modes (all spoken)
- nvidia-smi absent → "I can't see an NVIDIA GPU, sir."
- Driver/query error → a spoken reason, no traceback.

## TODO
- Surface per-process VRAM owners (which model holds the memory).
