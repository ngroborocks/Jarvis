---
name: system-monitor
description: Report CPU, memory, disk, and GPU health.
tools: system_stats, gpu_status, process_list
---

# System Monitor

Read-only health snapshot of this machine via `tools/sysinfo.py` (psutil +
nvidia-smi) — no network, no writes.

## Tools
- `system_stats` — CPU %, RAM used/total, disk used/total.
- `gpu_status` — GPU name, temp, VRAM, utilisation (nvidia-smi).
- `process_list` — top processes by memory.

All three are in `_SAFE_TOOLS` (read-only), so the local model can answer
"how's the system" / "what's my GPU doing" directly.

## Failure modes (all spoken, never silent)
- `psutil` missing → "the psutil package isn't installed."
- No NVIDIA / nvidia-smi absent → "I can't see an NVIDIA GPU."
- Query error → a spoken line with the reason; no traceback.

## TODO
- Optional thresholds + proactive alert into the daily brief (temp/VRAM high).
