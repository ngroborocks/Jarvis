"""Repair the v4 queue state that the mis-targeted v5 resume clobbered.

WHAT HAPPENED (2026-07-27 ~16:11)
Desktop\\RESUME-V5-CHAIN.bat was pressed to resume v5. resume_training.py was
hardcoded to v4 (STATE=queue_state.json, TASK_NAME=JarvisTrainQueueV4,
JOB="30b-general"), so instead it:

  * flipped the COMPLETED v4 job 30b-general from "completed" back to "running"
  * launched JarvisTrainQueueV4, which resumed that job from checkpoint-1082 --
    already at max_steps -- so the Trainer ran ZERO steps in 0.009 s
  * overwrote train_stats.json and the adapter-bank manifest with
    final_loss = 0.0 and train_runtime_s = 19.37
  * exited in ~30 s, having trained nothing, while 30b-general-v5 stayed paused
    at step 587

The wiring bug itself is fixed (see queue_registry.py). This script repairs the
leftover DATA, which the fix cannot undo on its own.

WEIGHTS ARE NOT AFFECTED. Verified by sha256: the bank's adapter_model.safetensors
is byte-identical (b85a32f34c264997adb49224...) to the untouched
checkpoint-1082 copy from Jul 24. A 0-step resume reloads and re-saves the same
tensors. Only metadata was damaged.

WHY IT STILL MATTERS. While 30b-general reads "running", the v4 queue looks
in-progress. Today the live v5 state is newer so detection still picks v5, but
once v5 finishes, v4 becomes the "active" queue and the next resume would re-run
that completed job all over again.

final_loss 0.30154196942800077 is the value this file itself carried before the
clobber (read from queue_state.json on 2026-07-26, one day earlier). It no longer
survives anywhere on disk -- runs_queue/30b-general/.../train_stats.json and the
bank manifest were both overwritten with 0.0. If you would rather not restore a
value that cannot be re-derived from disk, pass --status-only.

  python restore_v4_state.py                # DRY RUN, shows the diff, writes nothing
  python restore_v4_state.py --apply        # take a backup, then write
  python restore_v4_state.py --apply --status-only   # fix status, leave final_loss 0.0

Touches nothing else: no checkpoint, no adapter, no v5 state, no training process.
"""
from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = HERE / "queue_state.json"
JOB = "30b-general"

# Recorded in this same file on 2026-07-26, before the 2026-07-27 clobber.
FINAL_LOSS_BEFORE_CLOBBER = 0.30154196942800077

NOTE = (
    "RESTORED {when}. On 2026-07-27 ~16:11 the v5 RESUME button ran the V4 queue "
    "by mistake (resume_training.py hardcoded JarvisTrainQueueV4/30b-general). It "
    "resumed this ALREADY-COMPLETE job from checkpoint-1082, which was already at "
    "max_steps, so the Trainer ran ZERO steps in 0.009s and overwrote "
    "train_stats.json and the adapter-bank manifest with final_loss=0.0, leaving "
    "status=running. WEIGHTS UNAFFECTED: the bank adapter is byte-identical "
    "(sha256 b85a32f34c264997adb49224...) to the untouched checkpoint-1082 copy. "
    "status restored to completed{loss_clause}. Note that "
    "runs_queue/30b-general/20260716-113545/train_stats.json and the bank "
    "manifest.json STILL show final_loss 0.0 and train_runtime_s 19.37 -- both are "
    "artifacts of that 0-step run, not real training. Wiring fix: queue_registry.py."
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="actually write (default is a dry run)")
    ap.add_argument("--status-only", action="store_true",
                    help="restore status only; leave final_loss at 0.0")
    args = ap.parse_args()

    if not STATE.is_file():
        print(f"!! {STATE} not found")
        return 1

    d = json.loads(STATE.read_text(encoding="utf-8"))
    job = (d.get("jobs") or {}).get(JOB)
    if job is None:
        print(f"!! job {JOB!r} not in {STATE.name}; nothing to do")
        return 1

    changes: list[tuple[str, object, object]] = []
    if job.get("status") != "completed":
        changes.append((f"jobs.{JOB}.status", job.get("status"), "completed"))
    if d.get("status") != "complete":
        changes.append(("status", d.get("status"), "complete"))
    if not args.status_only and job.get("final_loss") == 0.0:
        changes.append((f"jobs.{JOB}.final_loss", 0.0, FINAL_LOSS_BEFORE_CLOBBER))

    if not changes:
        print("  nothing to repair — v4 state already looks correct.")
        return 0

    print(f"  {STATE}")
    for path, old, new in changes:
        print(f"    {path}: {old!r}  ->  {new!r}")

    if not args.apply:
        print("\n  DRY RUN — nothing written. Re-run with --apply to commit.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = STATE.with_suffix(f".json.bak-{stamp}")
    shutil.copy2(STATE, backup)
    print(f"\n  backup: {backup.name}")

    job["status"] = "completed"
    if not args.status_only:
        job["final_loss"] = FINAL_LOSS_BEFORE_CLOBBER
    loss_clause = ("" if args.status_only else
                   "; final_loss restored to the pre-clobber value")
    job["note"] = NOTE.format(when=datetime.now().date().isoformat(),
                              loss_clause=loss_clause)
    d["status"] = "complete"
    d["updated"] = datetime.now(timezone.utc).isoformat()

    STATE.write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")
    print("  written.")
    print("  Verify with:  python queue_registry.py   "
          "(v4 should no longer appear as active)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
