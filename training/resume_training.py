"""Operator RESUME switch for the training queue (Desktop double-click).

Undoes pause_training.py, against WHICHEVER queue is actually in progress:

  1. Detect the live queue from the state files (queue_registry). This used to be
     hardcoded to v4 -- STATE=queue_state.json, TASK_NAME=JarvisTrainQueueV4,
     JOB="30b-general" -- so resuming v5 cleared a hold on the COMPLETED v4 30B,
     launched the v4 task, and exited in ~30s having trained nothing.
  2. PREFLIGHT the resume and ABORT if it would restart at step 0 while
     checkpoints exist. Days of compute are not worth a silent fresh start.
  3. Clear the PAUSE sentinel so the daemon isn't stopped on its first step.
  4. Clear the hold: <state> job -> status="running", which is precisely what
     makes run_train_queue pass `--resume auto` (run_train_queue.py:~370);
     "pending" would start a FRESH run at step 0 and "skipped" would skip the job.
  5. Re-arm disk_guard.py (20 GB floor, debounced) detached, if not already up.
  6. Relaunch the queue DETACHED via that queue's OWN Task Scheduler task,
     falling back to its launcher .cmd. Registering the task needs elevation; if
     it is missing this prints the exact elevated command rather than silently
     falling back to a spawn that dies on reboot.

Never imports or touches supervisor.py, killswitch.py, brain/, or llm.py.
Deletes no checkpoints.

  python resume_training.py                 # auto-detect the live queue
  python resume_training.py --queue v5      # force a queue
  python resume_training.py --dry-run       # show what it WOULD do, start nothing
  python resume_training.py --no-launch     # make state resume-ready, don't start
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import disk_guard
import queue_registry as qr

HERE = Path(__file__).resolve().parent
SENTINEL = disk_guard.SENTINEL
LOCK = HERE / "runs_queue" / "queue.lock"
PY = HERE / ".venv" / "Scripts" / "python.exe"

DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def log(msg: str) -> None:
    print(f"[resume {datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def bail(msg: str) -> int:
    log("=" * 68)
    for line in msg.splitlines():
        log(f"!! {line}")
    log("=" * 68)
    return 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--floor-gb", type=float, default=20.0)
    ap.add_argument("--queue", default=None,
                    help="'v5' / 'v4'; default = auto-detect the live queue")
    ap.add_argument("--job", default=None,
                    help="override the job to resume (default: the queue's own)")
    ap.add_argument("--no-launch", action="store_true",
                    help="clear sentinel + hold and arm the guard, but don't start")
    ap.add_argument("--dry-run", action="store_true",
                    help="report the plan and change nothing")
    args = ap.parse_args()

    running = qr.queue_running_pids()
    if running and not args.dry_run:
        log(f"training is ALREADY running (pids {running}) — nothing to do.")
        return 0
    if running:
        # A dry run mutates nothing, so it is safe (and useful) to answer
        # "what would resume do?" while a run is in flight.
        log(f"NOTE: training is currently running (pids {running}). "
            "--dry-run changes nothing; reporting the plan anyway.")

    # --- 1. which queue? ------------------------------------------------------
    try:
        spec = qr.detect_active(args.queue)
    except KeyError as e:
        return bail(str(e))
    if spec is None:
        log("no queue has unfinished work — nothing to resume.")
        log(qr.describe())
        return 0

    job = args.job
    if job is None:
        aj = qr.active_job(spec)
        if aj is None:
            log(f"queue {spec.key} has no unfinished job — nothing to resume.")
            return 0
        job, status = aj
    else:
        status = qr.job_statuses(spec).get(job, "?")

    log(f"queue={spec.key}  state={spec.state_file}  job={job} (status={status!r})")
    log(f"task={spec.task_name}  launcher={spec.launcher}")

    # --- 2. abort guard -------------------------------------------------------
    rc = qr.resume_preflight(spec, job)
    if not rc.ok:
        return bail(
            f"{rc.detail}\n"
            "REFUSING to resume. Nothing was changed and no checkpoint was "
            "touched.\nInspect the run dir, then re-run with --job/--queue once "
            "the resume target is correct.")
    if rc.step > 0:
        log(f"preflight OK — will continue from step {rc.step} "
            f"({rc.checkpoint.name if rc.checkpoint else '?'})")
    else:
        log("preflight OK — no checkpoints; this is a legitimate fresh start")

    if args.dry_run:
        log("--dry-run: stopping here. Nothing changed, nothing started.")
        log(f"  would set {spec.state_file}: {job} {status!r} -> 'running'")
        log(f"  would launch: schtasks /Run /TN {spec.task_name}")
        return 0

    # --- 3. sentinel ----------------------------------------------------------
    if SENTINEL.exists():
        SENTINEL.unlink()
        log(f"cleared PAUSE sentinel {SENTINEL}")
    else:
        log("no PAUSE sentinel present")

    # --- 4. hold ---------------------------------------------------------------
    state_path = spec.state_path
    try:
        st = json.loads(state_path.read_text(encoding="utf-8"))
        j = st.setdefault("jobs", {}).setdefault(job, {})
        prev = j.get("status")
        j["status"] = qr.RESUME_STATUS   # -> run_train_queue passes --resume auto
        j.pop("hold", None)
        j.pop("hold_reason", None)
        st["status"] = "running"
        st["updated"] = datetime.now(timezone.utc).isoformat()
        state_path.write_text(json.dumps(st, indent=2, default=str), encoding="utf-8")
        log(f"hold cleared in {state_path.name}: {job} {prev!r} -> 'running' "
            "(--resume auto)")
    except Exception as e:  # noqa: BLE001
        return bail(f"could not update {state_path}: {e}")

    if LOCK.is_file():
        LOCK.unlink()
        log("removed stale queue.lock")

    # --- 5. disk guard ---------------------------------------------------------
    if not disk_guard.find_pids("disk_guard.py"):
        subprocess.Popen(
            [str(PY), str(HERE / "disk_guard.py"),
             "--floor-gb", str(args.floor_gb), "--interval", "45",
             "--consecutive", "4"],
            cwd=str(HERE), creationflags=DETACHED,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL)
        log(f"disk guard ARMED detached (floor {args.floor_gb}GB, debounced 4x45s)")
    else:
        log("disk guard already armed")

    if args.no_launch:
        log("--no-launch: state is resume-ready; not starting the queue.")
        return 0

    # --- 6. launch -------------------------------------------------------------
    return launch(spec)


def launch(spec: qr.QueueSpec) -> int:
    """Prefer the queue's own Task Scheduler task (survives reboot). A detached
    spawn does NOT survive one, so say so loudly rather than quietly degrading."""
    if not qr.task_registered(spec.task_name):
        log("-" * 68)
        log(f"Task Scheduler task '{spec.task_name}' is NOT registered.")
        if qr.is_elevated():
            log("This shell IS elevated — registering it now.")
            c = subprocess.run(
                ["schtasks", "/Create", "/TN", spec.task_name,
                 "/TR", f'"{spec.launcher_path}"', "/SC", "ONCE", "/ST", "00:00",
                 "/F", "/RL", "HIGHEST"], capture_output=True, text=True)
            if c.returncode == 0:
                log(f"registered '{spec.task_name}'")
            else:
                log(f"registration FAILED: {(c.stderr or c.stdout or '').strip()}")
        else:
            log("This shell is NOT elevated, so it cannot be registered here.")
            log("Falling back to a detached spawn, which WILL survive closing this")
            log("window but will NOT survive a reboot. To make it reboot-proof,")
            log("run this ONCE in an Administrator terminal:")
            log("")
            log(f"    {qr.register_task_command(spec)}")
            log("")
        log("-" * 68)

    if qr.task_registered(spec.task_name):
        r = subprocess.run(["schtasks", "/Run", "/TN", spec.task_name],
                           capture_output=True, text=True)
        if r.returncode == 0:
            log(f"launched DETACHED via Task Scheduler task '{spec.task_name}'")
            log(f"Watch: training\\logs\\{spec.orchestrator_log}")
            return 0
        log(f"schtasks /Run failed ({(r.stderr or r.stdout or '').strip()}); "
            "falling back to the launcher .cmd")

    launcher = spec.launcher_path
    if not launcher.is_file():
        return bail(f"launcher missing: {launcher}\n"
                    "Cannot start the queue. Create it, or register the task "
                    "above, then retry.")
    subprocess.Popen(["cmd", "/c", str(launcher)], cwd=str(HERE),
                     creationflags=DETACHED, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    log(f"launched DETACHED via {launcher.name} (NOT reboot-proof — see above)")
    log(f"Watch: training\\logs\\{spec.orchestrator_log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
