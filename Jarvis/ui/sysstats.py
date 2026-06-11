"""
Real system stats for the overlay HUD. Only imported by the overlay process.

v3: ALL polling happens on a background daemon thread — the render thread only
reads a cached dict. (Previously nvidia-smi, a 50-150ms blocking subprocess, ran
on the render thread every 2s: a visible frame hitch. And cpu_percent ran every
frame with a ~22ms window, which made the CPU readout jumpy nonsense.)

Provides: cpu_pct, ram_pct, gpu_temp, gpu_util, vram_used_mb, vram_total_mb,
and top_procs (top-5 processes by CPU, task-manager style).

Best-effort and crash-proof: missing psutil or nvidia-smi just yields None on
the affected fields ("n/a" in the HUD); nothing raises and nothing blocks.
"""

import os
import subprocess
import threading
import time

try:
    import psutil
    _HAVE_PSUTIL = True
except Exception:
    _HAVE_PSUTIL = False

_CPU_INTERVAL = 1.0          # cpu/ram poll period (s)
_GPU_INTERVAL = 2.0          # nvidia-smi poll period (s)
_PROC_INTERVAL = 2.5         # top-processes poll period (s)
_CPUTEMP_INTERVAL = 10.0     # ACPI thermal zone poll period (s) — spawns powershell

_lock = threading.Lock()
_cache = {
    "cpu_pct": None, "ram_pct": None, "cpu_temp": None,
    "ram_used_gb": None, "ram_total_gb": None,
    "gpu_temp": None, "gpu_util": None,
    "vram_used_mb": None, "vram_total_mb": None,
    "top_procs": [],          # [(name, cpu_pct), ...] max 5
}
_gpu_util_ema = None          # smoothed GPU load — raw nvidia-smi samples are
                              # instantaneous and swing wildly (Neil's report);
                              # Task Manager-style behavior needs averaging.
_cputemp_supported = True    # flips False after the first definitive failure
_thread_started = False

# Ignore OS idle/system aggregates in the process list.
_PROC_SKIP = {"system idle process", "idle", "system", "registry", "memory compression"}


def _poll_cpu_ram():
    if not _HAVE_PSUTIL:
        return
    try:
        cpu = psutil.cpu_percent(interval=None)     # window = full poll period
        vm = psutil.virtual_memory()
        with _lock:
            _cache["cpu_pct"] = round(cpu, 1)
            _cache["ram_pct"] = round(vm.percent, 1)
            _cache["ram_used_gb"] = round(vm.used / 2**30, 1)
            _cache["ram_total_gb"] = round(vm.total / 2**30, 1)
    except Exception:
        pass


def _poll_gpu(gpu_index: int = 0):
    try:
        out = subprocess.check_output(
            ["nvidia-smi",
             "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits", "-i", str(gpu_index)],
            text=True, stderr=subprocess.DEVNULL, timeout=3,
        )
        temp, util, used, total = [x.strip()
                                   for x in out.strip().splitlines()[0].split(",")]
        global _gpu_util_ema
        raw = int(util)
        _gpu_util_ema = raw if _gpu_util_ema is None else \
            round(0.6 * _gpu_util_ema + 0.4 * raw, 1)
        with _lock:
            _cache["gpu_temp"] = int(temp)
            _cache["gpu_util"] = _gpu_util_ema
            _cache["vram_used_mb"] = int(used)
            _cache["vram_total_mb"] = int(total)
    except Exception:
        with _lock:
            _cache["gpu_temp"] = _cache["gpu_util"] = None
            _cache["vram_used_mb"] = _cache["vram_total_mb"] = None


def _poll_cpu_temp():
    """Best-effort CPU temperature, two probes in order:
      1. LibreHardwareMonitor / OpenHardwareMonitor WMI (accurate; only there
         when one of those apps is running),
      2. ACPI thermal zone (many desktop boards, incl. Neil's, don't expose it).
    A definitive miss on both disables further attempts; the HUD shows n/a."""
    global _cputemp_supported
    if not _cputemp_supported:
        return
    # Probe 1: LHM/OHM sensor namespace.
    for ns in ("root/LibreHardwareMonitor", "root/OpenHardwareMonitor"):
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command",
                 f"(Get-CimInstance -Namespace {ns} -ClassName Sensor "
                 f"-ErrorAction Stop | Where-Object {{$_.SensorType -eq "
                 f"'Temperature' -and $_.Name -match 'CPU|Core'}})"
                 f".Value"],
                text=True, stderr=subprocess.DEVNULL, timeout=6,
            )
            temps = [float(v) for v in out.split() if
                     v.strip().replace(".", "", 1).isdigit()]
            temps = [t for t in temps if 5.0 < t < 120.0]
            if temps:
                with _lock:
                    _cache["cpu_temp"] = round(max(temps))
                return
        except Exception:
            continue
    # Probe 2: ACPI thermal zone.
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "(Get-CimInstance -Namespace root/wmi "
             "-ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop)"
             ".CurrentTemperature"],
            text=True, stderr=subprocess.DEVNULL, timeout=6,
        )
        vals = [int(v) for v in out.split() if v.strip().isdigit()]
        temps = [v / 10.0 - 273.15 for v in vals]
        temps = [t for t in temps if 5.0 < t < 120.0]
        if temps:
            with _lock:
                _cache["cpu_temp"] = round(max(temps))
            return
    except Exception:
        pass
    _cputemp_supported = False          # neither source exists on this box
    with _lock:
        _cache["cpu_temp"] = None


def _poll_procs():
    """Top-5 processes by CPU, aggregated by name (mini task manager).
    psutil's per-process cpu_percent measures since the PREVIOUS call on the
    same Process object, so values become meaningful from the second cycle —
    process_iter caches Process instances internally, which gives us that."""
    if not _HAVE_PSUTIL:
        return
    try:
        ncpu = psutil.cpu_count(logical=True) or 1
        agg: dict[str, float] = {}
        for p in psutil.process_iter(["name"]):
            try:
                cpu = p.cpu_percent(interval=None)
                name = (p.info["name"] or "?").removesuffix(".exe")
                if name.lower() in _PROC_SKIP or cpu <= 0:
                    continue
                agg[name] = agg.get(name, 0.0) + cpu
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        top = sorted(agg.items(), key=lambda kv: kv[1], reverse=True)[:5]
        # normalize: psutil is per-core*100; task-manager style is whole-machine
        top = [(n, round(v / ncpu, 1)) for n, v in top]
        with _lock:
            _cache["top_procs"] = top
    except Exception:
        pass


def _poller():
    last_cpu = last_gpu = last_proc = last_ct = 0.0
    while True:
        now = time.time()
        if now - last_cpu >= _CPU_INTERVAL:
            last_cpu = now
            _poll_cpu_ram()
        if now - last_gpu >= _GPU_INTERVAL:
            last_gpu = now
            _poll_gpu()
        if now - last_proc >= _PROC_INTERVAL:
            last_proc = now
            _poll_procs()
        if now - last_ct >= _CPUTEMP_INTERVAL:
            last_ct = now
            _poll_cpu_temp()
        time.sleep(0.25)


def _ensure_thread():
    global _thread_started
    if _thread_started:
        return
    _thread_started = True
    if _HAVE_PSUTIL:
        try:
            psutil.cpu_percent(interval=None)        # prime the system counter
        except Exception:
            pass
    threading.Thread(target=_poller, daemon=True, name="sysstats").start()


def stats() -> dict:
    """All cached stats. Never blocks; starts the poller on first call."""
    _ensure_thread()
    with _lock:
        return dict(_cache)


# --- back-compat wrappers (overlay v2 API) -----------------------------------
def cpu_ram() -> dict:
    s = stats()
    return {"cpu_pct": s["cpu_pct"], "ram_pct": s["ram_pct"]}


def gpu_stats(now: float, gpu_index: int = 0) -> dict:
    s = stats()
    return {"gpu_temp": s["gpu_temp"], "gpu_util": s["gpu_util"],
            "vram_used_mb": s["vram_used_mb"], "vram_total_mb": s["vram_total_mb"]}


def top_procs() -> list:
    return stats()["top_procs"]


def active_model() -> str:
    return os.getenv("OLLAMA_MODEL", "llama3.1:8b")


_loc_cache: str | None = None


def location() -> str:
    """Live location: JARVIS_LOCATION override, else IP geolocation (keyless,
    cached for the session — looked up once, off the render thread's first
    call is acceptable because stats() warms before the overlay needs it)."""
    override = os.getenv("JARVIS_LOCATION", "").strip()
    if override:
        return override
    global _loc_cache
    if _loc_cache is not None:
        return _loc_cache
    _loc_cache = "LOCATING..."

    def _lookup():
        global _loc_cache
        try:
            import json
            import urllib.request
            with urllib.request.urlopen(
                    "http://ip-api.com/json/?fields=city,region", timeout=8) as r:
                d = json.loads(r.read())
            city = (d.get("city") or "").upper()
            region = (d.get("region") or "").upper()
            _loc_cache = f"{city}, {region}" if city else "LOCATION N/A"
        except Exception:
            _loc_cache = "LOCATION N/A"

    threading.Thread(target=_lookup, daemon=True, name="geo").start()
    return _loc_cache
