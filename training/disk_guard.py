"""Disk floor guard for the unattended 30B training run.

Polls C: free space. When it drops below the floor (default 20 GB):
  1. GRACEFUL: drop the PAUSE sentinel so train_daemon saves a checkpoint and
     exits 0 at the next step boundary. The floor is set well above one
     checkpoint's footprint (~7.3 GB on the 30B) so the pause-save can land.
  2. CLEAN KILL: if the daemon hasn't exited within --grace-min, kill the queue
     runner FIRST (so its retry logic can't relaunch into the same wall) and
     then the daemon.
  3. QUARANTINE: move any weightless stub checkpoint-* dir (the signature of a
     save that died mid-serialize) into _corrupt_quarantine/, so a later
     `--resume auto` / get_last_checkpoint cannot select it.
  4. RE-HOLD: mark 30b-general skipped+hold in queue_state.json so neither the
     at-startup task nor a manual queue run auto-relaunches it.

Read-only with respect to the live assistant: never imports or touches
supervisor.py, killswitch.py, or brain/llm.py. Deletes nothing -- stubs are
moved, never removed.

  python disk_guard.py                      # arm with defaults
  python disk_guard.py --floor-gb 20 --interval 45
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN_DIR = HERE / "runs_queue" / "30b-general"
QUARANTINE = HERE / "_corrupt_quarantine"
STATE = HERE / "queue_state.json"
SENTINEL = HERE / "PAUSE"
LOG = HERE / "logs" / "disk_guard.log"

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def log(msg: str) -> None:
    line = f"[guard {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:  # noqa: BLE001
        pass


def free_gb(path: str = "C:\\") -> float:
    return shutil.disk_usage(path).free / (1024 ** 3)


def _procs() -> list[tuple[int, str]]:
    """[(pid, commandline)] for every python process (via CIM)."""
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR "
        "Name='pythonw.exe'\" | Select-Object ProcessId,CommandLine | "
        "ConvertTo-Json -Compress"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            text=True, timeout=30, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        return []
    out = (out or "").strip()
    if not out:
        return []
    try:
        data = json.loads(out)
    except Exception:  # noqa: BLE001
        return []
    if isinstance(data, dict):
        data = [data]
    return [(int(d["ProcessId"]), d.get("CommandLine") or "")
            for d in data if d.get("ProcessId")]


def find_pids(needle: str) -> list[int]:
    me = os.getpid()
    return [p for p, c in _procs() if needle in c and p != me]


def kill(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                   capture_output=True, timeout=30)


def quarantine_stubs() -> list[str]:
    """Move checkpoint-* dirs with no real adapter weights into quarantine."""
    moved = []
    if not RUN_DIR.is_dir():
        return moved
    for run in RUN_DIR.iterdir():
        if not run.is_dir() or run.name.startswith("_"):
            continue
        for ck in run.iterdir():
            if not ck.is_dir() or not ck.name.startswith("checkpoint-"):
                continue
            w = ck / "adapter_model.safetensors"
            if w.is_file() and w.stat().st_size > 1 << 20:
                continue  # real weights -- leave alone
            QUARANTINE.mkdir(parents=True, exist_ok=True)
            dest = QUARANTINE / f"{run.name}_{ck.name}_{int(time.time())}"
            try:
                shutil.move(str(ck), str(dest))
                moved.append(f"{ck.name} -> {dest.name}")
                log(f"QUARANTINED stub checkpoint: {ck} -> {dest}")
            except Exception as e:  # noqa: BLE001
                log(f"quarantine failed for {ck}: {e}")
    return moved


def _active_target() -> tuple[Path, str]:
    """(state file, job) to re-hold: whichever queue is actually in progress.

    This used to be hardcoded to STATE + "30b-general" (v4). With a v5 job live
    that meant a disk-floor trip would hold the WRONG job in the WRONG file --
    stopping training via the sentinel but leaving the live job marked running,
    so the next launch would walk straight back into a full disk.
    """
    try:
        sys.path.insert(0, str(HERE))
        import queue_registry as qr
        spec = qr.detect_active()
        if spec is not None:
            aj = qr.active_job(spec)
            if aj is not None:
                return spec.state_path, aj[0]
    except Exception as e:  # noqa: BLE001
        log(f"queue detection failed ({e}); falling back to {STATE.name}/30b-general")
    return STATE, "30b-general"


def rehold(reason: str) -> None:
    state_path, job = _active_target()
    try:
        st = json.loads(state_path.read_text(encoding="utf-8"))
        j = st.setdefault("jobs", {}).setdefault(job, {})
        j["status"] = "skipped"
        j["hold"] = True
        j["hold_reason"] = reason
        st["updated"] = datetime.now(timezone.utc).isoformat()
        state_path.write_text(json.dumps(st, indent=2, default=str), encoding="utf-8")
        log(f"RE-HELD {job} in {state_path.name}: {reason}")
    except Exception as e:  # noqa: BLE001
        log(f"re-hold failed: {e}")


def notify(msg: str) -> None:
    try:
        sys.path.insert(0, str(HERE))
        import notify as _n
        _n.send("Jarvis disk guard", msg, priority="max", tags="rotating_light")
    except Exception as e:  # noqa: BLE001
        log(f"notify failed: {e}")


def trip(floor: float, grace_min: float) -> None:
    cur = free_gb()
    log(f"!! FLOOR TRIPPED: C: free {cur:.1f}GB < {floor}GB -- graceful stop")
    notify(f"Disk floor {floor}GB tripped (free {cur:.1f}GB). Pausing 30B.")

    SENTINEL.write_text(f"disk guard {datetime.now().isoformat()}", encoding="utf-8")
    log(f"PAUSE sentinel written -> {SENTINEL}")

    deadline = time.time() + grace_min * 60
    while time.time() < deadline:
        if not find_pids("train_daemon.py"):
            log("daemon exited gracefully (checkpoint saved)")
            break
        time.sleep(15)
    else:
        log(f"daemon still alive after {grace_min}min -- CLEAN KILL")
        for pid in find_pids("run_train_queue.py"):
            log(f"killing queue runner pid {pid}")
            kill(pid)
        for pid in find_pids("train_daemon.py"):
            log(f"killing daemon pid {pid}")
            kill(pid)
        time.sleep(5)

    for pid in find_pids("run_train_queue.py"):
        log(f"stopping lingering queue runner pid {pid}")
        kill(pid)

    moved = quarantine_stubs()
    rehold(f"Disk guard tripped {datetime.now().isoformat()} at {cur:.1f}GB free "
           f"(floor {floor}GB). Free space before resuming.")
    try:
        if SENTINEL.exists():
            SENTINEL.unlink()
            log("cleared PAUSE sentinel")
    except Exception:  # noqa: BLE001
        pass
    notify(f"30B stopped at {cur:.1f}GB free. Stubs quarantined: "
           f"{moved or 'none'}. 30b-general re-held.")
    log("guard actions complete -- exiting")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--floor-gb", type=float, default=20.0)
    ap.add_argument("--interval", type=float, default=45.0)
    ap.add_argument("--grace-min", type=float, default=20.0,
                    help="wait this long for a graceful pause before killing")
    ap.add_argument("--consecutive", type=int, default=4,
                    help="consecutive sub-floor readings required to trip")
    args = ap.parse_args()

    log(f"ARMED: floor={args.floor_gb}GB interval={args.interval}s "
        f"grace={args.grace_min}min consecutive={args.consecutive} "
        f"pid={os.getpid()} free={free_gb():.1f}GB")

    # Loading the 30B makes Windows balloon the system-managed pagefile by tens
    # of GB for a few minutes, then release it. That transient dip is NOT disk
    # pressure from training, so require N consecutive sub-floor readings before
    # tripping rather than reacting to a single sample.
    strikes = 0
    last_report = 0.0
    while True:
        cur = free_gb()
        if cur < args.floor_gb:
            strikes += 1
            log(f"below floor: {cur:.1f}GB < {args.floor_gb} "
                f"(strike {strikes}/{args.consecutive})")
            if strikes >= args.consecutive:
                trip(args.floor_gb, args.grace_min)
                return 0
            time.sleep(args.interval)
            continue
        if strikes:
            log(f"recovered to {cur:.1f}GB — strikes reset")
            strikes = 0
        if time.time() - last_report > 900:  # heartbeat every 15min
            alive = bool(find_pids("train_daemon.py"))
            log(f"ok: C: free {cur:.1f}GB (floor {args.floor_gb}) "
                f"daemon_alive={alive}")
            last_report = time.time()
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
