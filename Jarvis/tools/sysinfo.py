"""
Read-only system telemetry (System-control batch).

Three local, read-only tools — no network, no spend, no writes — backing the
system-monitor, gpu-manager, and (the read half of) process-control skills:

- `system_stats()` — CPU%, RAM, disk via `psutil`.
- `gpu_status()`  — GPU name / temp / VRAM / utilisation via `nvidia-smi`.
- `process_list()` — top processes by memory via `psutil`.

All three are safe for the local model (`_SAFE_TOOLS`): they only READ. Killing
or renicing a process is a destructive scope and is deliberately NOT here — it is
a confirm-gated TODO on the process-control skill.

Every dependency is imported lazily and every failure (missing psutil, no NVIDIA
driver, nvidia-smi absent, query error) returns an explicit spoken line — never
a silent empty and never an uncaught traceback.
"""

import shutil
import subprocess

from tools import registry


def _psutil():
    try:
        import psutil
        return psutil
    except Exception:
        return None


def system_stats(_: str | None = None) -> str:
    """Spoken CPU / memory / disk snapshot (read-only)."""
    ps = _psutil()
    if ps is None:
        return ("I can't read the system stats, sir — the psutil package isn't "
                "installed.")
    try:
        cpu = ps.cpu_percent(interval=0.3)
        vm = ps.virtual_memory()
        disk = ps.disk_usage("C:\\" if shutil.os.name == "nt" else "/")
    except Exception as e:
        raise registry.ToolError(f"system stats lookup failed: {e}") from e
    gb = 1024 ** 3
    return (f"CPU at {cpu:.0f} percent, sir. Memory "
            f"{vm.used / gb:.1f} of {vm.total / gb:.1f} gigabytes "
            f"({vm.percent:.0f} percent). Disk "
            f"{disk.used / gb:.0f} of {disk.total / gb:.0f} gigabytes used.")


def _nvidia_smi() -> list[dict]:
    """Query nvidia-smi for per-GPU stats. Raises if unavailable."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        raise FileNotFoundError("nvidia-smi not found")
    fields = "name,temperature.gpu,memory.used,memory.total,utilization.gpu"
    out = subprocess.run(
        [exe, f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
        capture_output=True, text=True, timeout=10)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "nvidia-smi error")
    gpus = []
    for line in out.stdout.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        gpus.append({"name": parts[0], "temp": parts[1], "mem_used": parts[2],
                     "mem_total": parts[3], "util": parts[4]})
    return gpus


def gpu_status(_: str | None = None) -> str:
    """Spoken GPU temp / VRAM / utilisation (read-only; nvidia-smi)."""
    try:
        gpus = _nvidia_smi()
    except FileNotFoundError:
        return ("I can't see an NVIDIA GPU, sir — nvidia-smi isn't on this "
                "machine.")
    except Exception as e:
        return f"I couldn't read the GPU, sir: {e}."
    if not gpus:
        return "nvidia-smi returned no GPUs, sir."
    bits = []
    for g in gpus:
        bits.append(f"{g['name']} at {g['temp']} degrees, "
                    f"{g['mem_used']} of {g['mem_total']} megabytes VRAM, "
                    f"{g['util']} percent load")
    return "GPU, sir: " + "; ".join(bits) + "."


def process_list(_: str | None = None) -> str:
    """Spoken top-5 processes by memory (read-only)."""
    ps = _psutil()
    if ps is None:
        return ("I can't list processes, sir — the psutil package isn't "
                "installed.")
    try:
        procs = []
        for p in ps.process_iter(["name", "memory_info"]):
            try:
                mem = p.info["memory_info"].rss if p.info["memory_info"] else 0
                procs.append((p.info["name"] or "?", mem))
            except Exception:
                continue
    except Exception as e:
        raise registry.ToolError(f"process list failed: {e}") from e
    if not procs:
        return "I couldn't read any processes, sir."
    procs.sort(key=lambda t: t[1], reverse=True)
    mb = 1024 ** 2
    top = "; ".join(f"{n} ({m / mb:.0f} MB)" for n, m in procs[:5])
    return f"Top processes by memory, sir: {top}."


registry.register("system_stats", system_stats,
                  description="Read-only CPU/memory/disk snapshot (psutil).")
registry.register("gpu_status", gpu_status,
                  description="Read-only GPU temp/VRAM/utilisation (nvidia-smi).")
registry.register("process_list", process_list,
                  description="Read-only top processes by memory (psutil).")
