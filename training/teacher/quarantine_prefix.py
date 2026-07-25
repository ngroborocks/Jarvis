"""Quarantine scene-blind (PRE-fix) v5 traces so the refill regenerates them
under the fixed harness.

The 2026-07-25 06:05 UTC run executed before fix/v5-sick-categories landed, so
its traces were produced by a teacher that could not see the screen state.
They are a small minority (213 of 3,217) and were NOT the cause of the gate
failure — see V5_CONTAMINATION_DIAGNOSIS.md §3 — but they are still
scene-blind data and must not be trained on.

What this does, in order:
  1. Copies every PRE-fix trace row into teacher/quarantine/ (kept forever for
     forensics — nothing is ever deleted).
  2. Rewrites each trace file with its POST-fix rows only.
  3. Rewrites each progress/*_done.txt to list only seeds that still have a
     POST-fix trace, so the refill re-runs the quarantined ones.
  4. Filters teacher/graded_v5.jsonl down to surviving traces.

Safe to re-run (idempotent): a second pass finds no PRE-fix rows and changes
nothing.

  python quarantine_prefix.py --dry-run     # report only, touch nothing
  python quarantine_prefix.py               # do it
"""
from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import config

HERE = Path(__file__).resolve().parent
TRACES = config.TRACES_DIR
PROGRESS = config.PROGRESS_DIR
QUARANTINE = HERE / "quarantine"
GRADED = HERE / "graded_v5.jsonl"

# Traces at/after this were produced by the fixed, scene-aware harness.
POSTFIX_TS = "2026-07-25T07:30:00"


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--since", default=POSTFIX_TS,
                    help="traces BEFORE this ISO timestamp are quarantined")
    args = ap.parse_args()

    trace_files = sorted(TRACES.glob("v5_*.jsonl"))
    if not trace_files:
        print(f"[quarantine] no v5 traces under {TRACES}; nothing to do")
        return 0

    total_pre = total_post = 0
    pre_by_cat: Counter = Counter()
    quarantined_ids: set[str] = set()
    surviving_by_file: dict[Path, list[dict]] = {}
    pre_by_file: dict[Path, list[dict]] = {}

    for p in trace_files:
        rows = read_jsonl(p)
        pre = [r for r in rows if r.get("ts", "") < args.since]
        post = [r for r in rows if r.get("ts", "") >= args.since]
        total_pre += len(pre)
        total_post += len(post)
        for r in pre:
            pre_by_cat[r.get("meta", {}).get("category")] += 1
            tid = r.get("meta", {}).get("task_id")
            if tid:
                quarantined_ids.add(tid)
        if pre:
            pre_by_file[p] = pre
            surviving_by_file[p] = post

    # a seed is only rescheduled if it has NO post-fix trace anywhere
    post_ids = {r.get("meta", {}).get("task_id")
                for p in trace_files for r in read_jsonl(p)
                if r.get("ts", "") >= args.since}
    reschedule = quarantined_ids - post_ids

    print(f"[quarantine] {len(trace_files)} trace files: "
          f"{total_pre} PRE-fix / {total_post} POST-fix")
    print(f"[quarantine] pre-fix by category: {dict(pre_by_cat)}")
    print(f"[quarantine] seeds to reschedule (no post-fix attempt): "
          f"{len(reschedule)}")

    if not total_pre:
        print("[quarantine] nothing to quarantine — already clean")
        return 0
    if args.dry_run:
        print("[quarantine] --dry-run: no files touched")
        return 0

    QUARANTINE.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = QUARANTINE / stamp
    dest.mkdir()

    for p, pre in pre_by_file.items():
        # keep a full copy of the original file before rewriting it
        shutil.copy2(p, dest / f"{p.stem}.original.jsonl")
        with open(dest / f"{p.stem}.prefix.jsonl", "w", encoding="utf-8") as f:
            for r in pre:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        with open(p, "w", encoding="utf-8") as f:
            for r in surviving_by_file[p]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[quarantine] originals + pre-fix rows -> {dest}")

    # rebuild done-markers from the surviving traces
    kept_by_prefix: dict[str, set[str]] = {}
    for p in trace_files:
        kept_by_prefix[p.stem] = {r.get("meta", {}).get("task_id")
                                  for r in read_jsonl(p)}
    reset = 0
    for prog in sorted(PROGRESS.glob("v5_*_done.txt")):
        stem = prog.name[:-len("_done.txt")]
        kept = kept_by_prefix.get(stem)
        if kept is None:
            continue
        had = [x for x in prog.read_text().split() if x.strip()]
        now = [x for x in had if x in kept]
        if len(now) != len(had):
            shutil.copy2(prog, dest / prog.name)
            prog.write_text("\n".join(now) + ("\n" if now else ""),
                            encoding="utf-8")
            reset += len(had) - len(now)
    print(f"[quarantine] done-markers cleared for {reset} seeds "
          "(they will be regenerated by the refill)")

    if GRADED.exists():
        rows = read_jsonl(GRADED)
        keep = [g for g in rows
                if g.get("task_id") in kept_by_prefix.get(
                    Path(g.get("trace_file", "")).stem, set())]
        if len(keep) != len(rows):
            shutil.copy2(GRADED, dest / GRADED.name)
            with open(GRADED, "w", encoding="utf-8") as f:
                for g in keep:
                    f.write(json.dumps(g, ensure_ascii=False) + "\n")
            print(f"[quarantine] graded pool {len(rows)} -> {len(keep)} rows")

    print("[quarantine] DONE. Re-bank with: python bank_dataset_v5.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
