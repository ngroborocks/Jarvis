"""Operator GRACEFUL-PAUSE switch for the training queue (Desktop double-click).

Same mechanism the disk guard uses, driven by hand instead of by a disk floor:

  1. Write the PAUSE sentinel (training/PAUSE) that train_daemon's PauseCallback
     polls in `on_step_end`. The in-flight step FINISHES, then the Trainer sets
     control.should_save + should_training_stop -> a full checkpoint (weights +
     optimizer + scheduler + RNG) lands and the daemon exits 0.
  2. Wait for train_daemon.py AND run_train_queue.py to exit, so the queue
     runner's own post-pause `status = "running"` write happens BEFORE we hold.
  3. Quarantine any weightless stub checkpoint (belt-and-braces; a graceful pause
     shouldn't make one), stop the disk guard, clear the sentinel.
  4. RE-HOLD 30b-general (status=skipped + hold) so neither the at-logon
     Task Scheduler trigger nor a manual queue run auto-relaunches it.

Resume with RESUME-TRAINING.bat / resume_training.py -- the daemon's
`--resume auto` picks the checkpoint written in step 1.

Never imports or touches supervisor.py, killswitch.py, brain/, or llm.py.
Deletes no checkpoints: stubs are moved, never removed.

  python pause_training.py                  # pause + wait + hold
  python pause_training.py --no-wait        # just drop the sentinel and exit
  python pause_training.py --timeout-min 45
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import disk_guard  # sentinel path, pid helpers, quarantine -- one source of truth
import queue_registry as qr  # which queue/job is actually live

HERE = Path(__file__).resolve().parent
SENTINEL = disk_guard.SENTINEL          # C:\...\Jarvis\training\PAUSE

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def log(msg: str) -> None:
    print(f"[pause {datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout-min", type=float, default=45.0,
                    help="how long to wait for the graceful stop before giving up")
    ap.add_argument("--no-wait", action="store_true",
                    help="drop the sentinel and exit without waiting/holding")
    ap.add_argument("--queue", default=None,
                    help="'v5' / 'v4'; default = auto-detect the live queue")
    ap.add_argument("--job", default=None,
                    help="override the job to hold (default: the queue's own)")
    args = ap.parse_args()

    # Which queue/job is live? Hardcoding v4 here is what made the v5 pause hold
    # the wrong job in the wrong state file.
    try:
        spec = qr.detect_active(args.queue)
    except KeyError as e:
        log(f"!! {e}")
        return 1
    if spec is None:
        spec = qr.QUEUES[0]
        log(f"no queue has unfinished work; defaulting to {spec.key} for the hold")
    state_path = spec.state_path
    aj = qr.active_job(spec)
    job = args.job or (aj[0] if aj else None)
    if job is None:
        log(f"queue {spec.key} has no unfinished job to hold; "
            "sentinel will still be written")
    log(f"queue={spec.key}  state={state_path.name}  job={job}")

    daemon = disk_guard.find_pids("train_daemon.py")
    queue = disk_guard.find_pids("run_train_queue.py")
    log(f"daemon pids={daemon or 'none'}  queue pids={queue or 'none'}")

    SENTINEL.write_text(
        f"manual operator pause {datetime.now().isoformat()}", encoding="utf-8")
    log(f"PAUSE sentinel written -> {SENTINEL}")

    if not daemon and not queue:
        log("nothing is training right now; sentinel left in place as a hold.")
    if args.no_wait:
        log("--no-wait: not waiting for the step to finish. Done.")
        return 0

    log("waiting for the current step to finish + checkpoint to save "
        f"(up to {args.timeout_min}min)...")
    deadline = time.time() + args.timeout_min * 60
    while time.time() < deadline:
        if not disk_guard.find_pids("train_daemon.py") and \
           not disk_guard.find_pids("run_train_queue.py"):
            log("daemon + queue runner exited gracefully (checkpoint saved)")
            break
        time.sleep(10)
    else:
        log(f"!! still running after {args.timeout_min}min. Sentinel LEFT IN PLACE "
            "-- the pause will land at the next step boundary. NOT holding the "
            "job (re-run this script to finish the hold). Nothing was killed.")
        return 1

    moved = disk_guard.quarantine_stubs()
    if moved:
        log(f"quarantined stub checkpoints: {moved}")

    for pid in disk_guard.find_pids("disk_guard.py"):
        log(f"stopping disk guard pid {pid} (re-armed by RESUME-TRAINING)")
        disk_guard.kill(pid)

    if job is None:
        log("no job to re-hold; sentinel left in place as the backstop")
    else:
        try:
            st = json.loads(state_path.read_text(encoding="utf-8"))
            j = st.setdefault("jobs", {}).setdefault(job, {})
            j["status"] = "skipped"
            j["hold"] = True
            j["hold_reason"] = (
                f"Manual operator pause {datetime.now().isoformat()} "
                "(PAUSE-TRAINING.bat). Resume with RESUME-TRAINING.bat.")
            st["status"] = "paused"
            st["updated"] = datetime.now(timezone.utc).isoformat()
            state_path.write_text(json.dumps(st, indent=2, default=str),
                                  encoding="utf-8")
            log(f"RE-HELD {job} in {state_path.name} -- it will not auto-relaunch")
        except Exception as e:  # noqa: BLE001
            log(f"re-hold FAILED ({e}); sentinel left in place as the backstop")
            return 1

    try:
        SENTINEL.unlink()
        log("cleared PAUSE sentinel")
    except FileNotFoundError:
        pass

    log(f"PAUSED cleanly. Last checkpoint: {_last_checkpoint(spec, job)}")
    log("Resume any time with Desktop\\RESUME-TRAINING.bat")
    return 0


def _last_checkpoint(spec: qr.QueueSpec, job: str | None) -> str:
    """Report the checkpoint the operator will actually resume from. Uses the
    job's declared runs_dir rather than disk_guard's v4-only RUN_DIR, and the
    full-depth scan -- `ls runs_queue/<job>/checkpoint-*` finds nothing because
    checkpoints sit inside a timestamped run dir one level down."""
    if job is None:
        return "(no job)"
    runs_dir = qr.job_runs_dir(spec, job)
    if runs_dir is None:
        return "(runs_dir not resolvable)"
    cks = qr.all_checkpoints(runs_dir)
    return str(cks[-1][1]) if cks else "(none found)"


if __name__ == "__main__":
    raise SystemExit(main())
