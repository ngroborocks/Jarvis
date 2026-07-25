"""Backing logic for Desktop\\PAUSE-V5-CHAIN.bat / RESUME-V5-CHAIN.bat.

The chain has THREE stages that can be live, each with its own sentinel:

  generation  jarvis-v5-data\\training\\teacher\\PAUSE      (generate_v5 workers)
  watcher     jarvis-v5-data\\training\\chain_v5_train.PAUSE (--arm poller)
  training    Jarvis\\training\\PAUSE                        (train_daemon)

One button has to stop whichever is running, and be a harmless no-op with a
clear message when none is. The .bat writes/deletes the sentinels itself
FIRST (same belt-and-braces pattern as v4's PAUSE-TRAINING.bat, so a pause
still lands if the venv is broken); this module then reports what it actually
caught and, on resume, re-arms the right stage.

  python chain_v5_switch.py --pause
  python chain_v5_switch.py --resume
  python chain_v5_switch.py --status
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent                     # worktree/training
MAIN_TRAINING = Path(r"C:\Users\NEILG\Desktop\Jarvis\training")

GEN_PAUSE = HERE / "teacher" / "PAUSE"
WATCHER_PAUSE = HERE / "chain_v5_train.PAUSE"
TRAIN_PAUSE = MAIN_TRAINING / "PAUSE"
GEN_CHECKPOINT = HERE / "teacher" / "generate_v5_checkpoint.json"
QUEUE_STATE_V5 = MAIN_TRAINING / "queue_state_v5.json"


def notify(title: str, message: str, tags: str = "") -> None:
    if os.environ.get("CHAIN_V5_NTFY") == "0":
        print(f"  [ntfy suppressed] {title}: {message}")
        return
    try:
        sys.path.insert(0, str(HERE))
        import notify as notify_mod
        notify_mod.send(title, message, tags=tags or None)
    except Exception as e:  # noqa: BLE001
        print(f"  (ntfy unavailable, ignored: {e})")


def _proc_running(needle: str) -> bool:
    """Is some python process running with `needle` in its command line?"""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name like '%python%'\" | "
             "Select-Object -ExpandProperty CommandLine"],
            capture_output=True, text=True, timeout=60)
        return needle.lower() in (r.stdout or "").lower()
    except Exception:  # noqa: BLE001
        return False


def detect() -> dict:
    """What is actually live right now."""
    gen_phase = None
    if GEN_CHECKPOINT.is_file():
        try:
            gen_phase = json.loads(
                GEN_CHECKPOINT.read_text(encoding="utf-8")).get("phase")
        except Exception:  # noqa: BLE001
            gen_phase = "(unreadable)"

    queue_job = None
    if QUEUE_STATE_V5.is_file():
        try:
            st = json.loads(QUEUE_STATE_V5.read_text(encoding="utf-8"))
            for name, v in (st.get("jobs") or {}).items():
                if v.get("status") == "running":
                    queue_job = name
                    break
        except Exception:  # noqa: BLE001
            pass

    return {
        "generation_running": _proc_running("generate_v5.py"),
        "generation_phase": gen_phase,
        "watcher_running": _proc_running("chain_v5_train.py"),
        "training_running": _proc_running("train_daemon.py")
                            or _proc_running("run_train_queue.py"),
        "training_job": queue_job,
        "sentinels": {
            "generation": GEN_PAUSE.is_file(),
            "watcher": WATCHER_PAUSE.is_file(),
            "training": TRAIN_PAUSE.is_file(),
        },
    }


def cmd_status() -> int:
    d = detect()
    print("  STAGE STATUS")
    print(f"    generation : {'RUNNING' if d['generation_running'] else 'not running'}"
          f"   (last checkpoint phase: {d['generation_phase']})")
    print(f"    watcher    : {'RUNNING' if d['watcher_running'] else 'not running'}")
    print(f"    training   : {'RUNNING' if d['training_running'] else 'not running'}"
          + (f"   (job: {d['training_job']})" if d["training_job"] else ""))
    print("  SENTINELS (present = that stage is held)")
    for k, v in d["sentinels"].items():
        print(f"    {k:11s}: {'PRESENT' if v else '-'}")
    return 0


def cmd_pause() -> int:
    """The .bat has already written all three sentinels. Report what that
    actually caught, so the operator knows what they just stopped."""
    d = detect()
    stopped = []
    if d["generation_running"]:
        stopped.append("generation (workers finish the in-flight task, "
                       "checkpoint, then exit)")
    if d["watcher_running"]:
        stopped.append("watcher (exits WITHOUT launching training)")
    if d["training_running"]:
        stopped.append(f"training{' - ' + d['training_job'] if d['training_job'] else ''} "
                       "(current step finishes, full checkpoint is written, "
                       "then the daemon exits)")

    print()
    if stopped:
        print("  PAUSED:")
        for s in stopped:
            print(f"    - {s}")
        print()
        print("  Nothing is killed and nothing is lost. A training pause can")
        print("  take several minutes (one 30B step ~37s, plus writing the")
        print("  checkpoint). Leave this window open until it settles.")
        msg = "; ".join(s.split(" (")[0] for s in stopped)
        notify("v5 chain", f"chain paused by operator - stopped: {msg}",
               "double_vertical_bar")
    else:
        print("  Nothing was running - no stage to pause.")
        print("  The sentinels are now in place, so if anything is started")
        print("  before you run RESUME-V5-CHAIN.bat, it will hold immediately.")
        notify("v5 chain", "pause pressed, but nothing was running", "information_source")

    print()
    print("  Sentinels now present:")
    for k, v in detect()["sentinels"].items():
        print(f"    {k:11s}: {'PRESENT' if v else '-'}")
    print()
    print("  Resume with RESUME-V5-CHAIN.bat")
    return 0


def cmd_resume() -> int:
    """The .bat has already deleted all three sentinels. Re-arm the right
    stage for wherever the chain actually is."""
    d = detect()
    print()
    print("  Sentinels cleared.")

    # 1) training mid-queue -> hand back to the proven v4 resume path
    if d["training_job"] or d["training_running"]:
        print(f"  Stage: TRAINING (job {d['training_job'] or 'in progress'}).")
        print("  Resuming via the v4 resume path (train_daemon --resume auto")
        print("  continues from the newest checkpoint; it never restarts at 0).")
        py = MAIN_TRAINING / ".venv" / "Scripts" / "python.exe"
        if py.is_file():
            r = subprocess.run([str(py), "resume_training.py"],
                               cwd=str(MAIN_TRAINING))
            print(f"  resume_training.py exit={r.returncode}")
        else:
            print(f"  !! venv python missing ({py}); run RESUME-TRAINING.bat by hand.")
        notify("v5 chain", "chain resumed (training)", "arrow_forward")
        return 0

    # 2) generation finished but training never started -> re-arm the watcher
    if d["generation_phase"] == "done":
        print("  Stage: generation is COMPLETE but training has not started.")
        print("  Re-arming the watcher in a new window...")
        try:
            subprocess.Popen(
                ["cmd", "/c", "start", "Jarvis v5 chain watcher", "cmd", "/k",
                 sys.executable, str(HERE / "chain_v5_train.py"), "--arm"],
                cwd=str(HERE))
            print("  Watcher re-armed (it will gate, then launch training).")
        except Exception as e:  # noqa: BLE001
            print(f"  !! could not auto-start the watcher ({e}). Run by hand:")
            print(f"     python {HERE / 'chain_v5_train.py'} --arm")
        notify("v5 chain", "chain resumed (watcher re-armed)", "arrow_forward")
        return 0

    # 3) generation unfinished -> print the relaunch command (do NOT auto-spend)
    print(f"  Stage: GENERATION is unfinished (last phase: "
          f"{d['generation_phase'] or 'never started'}).")
    print()
    print("  Generation is NOT auto-restarted, because it spends real money.")
    print("  Relaunch it yourself with:")
    print()
    print(f"    cd {HERE}")
    print("    python generate_v5.py --provider-map teacher/bakeoff_provider_map.json")
    print()
    print("  Then arm the watcher in a SECOND window:")
    print(f"    python {HERE / 'chain_v5_train.py'} --arm")
    notify("v5 chain", "chain resumed (generation still needs relaunching by hand)",
           "arrow_forward")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    m = ap.add_mutually_exclusive_group(required=True)
    m.add_argument("--pause", action="store_true")
    m.add_argument("--resume", action="store_true")
    m.add_argument("--status", action="store_true")
    args = ap.parse_args()
    if args.status:
        return cmd_status()
    return cmd_pause() if args.pause else cmd_resume()


if __name__ == "__main__":
    raise SystemExit(main())
