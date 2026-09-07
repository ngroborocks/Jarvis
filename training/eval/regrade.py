"""Re-grade saved eval result files with the CURRENT grade_v2 and report the
delta against the grade stored in each record (the grade the run was scored
with at the time).

    python regrade.py results_v4_30b_final.jsonl results_v5_30b_final.jsonl ...
    python regrade.py --all          # every results_*_final.jsonl in this dir

Read-only: never rewrites the result files. Prints per-file totals, the
per-category split, and every task whose verdict changed with the reason.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
TRAINING = EVAL_DIR.parent
sys.path.insert(0, str(TRAINING / "teacher"))
sys.path.insert(0, str(TRAINING))

import grade_tier0  # noqa: E402


def regrade_file(path: Path) -> dict:
    recs = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()
            if l.strip()]
    old_pass = new_pass = 0
    by_cat_old, by_cat_new, by_cat_n = Counter(), Counter(), Counter()
    changed = []
    for r in recs:
        m = r.get("meta", {})
        cat = m.get("expected_outcome", "success")
        old = m.get("grade") == "PASS"
        new, reasons = grade_tier0.grade_v2(r)
        by_cat_n[cat] += 1
        old_pass += old; new_pass += new
        by_cat_old[cat] += old; by_cat_new[cat] += new
        if old != new:
            changed.append((m.get("task_id"), cat, "PASS" if old else "FAIL",
                            "PASS" if new else "FAIL", reasons))
    return {"file": path.name, "n": len(recs), "old_pass": old_pass,
            "new_pass": new_pass, "by_cat": {c: (by_cat_old[c], by_cat_new[c], by_cat_n[c])
                                             for c in sorted(by_cat_n)},
            "changed": changed}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    files = [EVAL_DIR / f for f in args.files]
    if args.all or not files:
        files = sorted(EVAL_DIR.glob("results_*_final.jsonl"))
    for f in files:
        rep = regrade_file(f)
        print(f"\n== {rep['file']}: old {rep['old_pass']}/{rep['n']} -> new "
              f"{rep['new_pass']}/{rep['n']}  (delta {rep['new_pass'] - rep['old_pass']:+d})")
        for cat, (o, n, tot) in rep["by_cat"].items():
            print(f"   {cat:15s} old {o}/{tot}  new {n}/{tot}")
        for tid, cat, o, n, reasons in rep["changed"]:
            print(f"   {tid} [{cat}] {o} -> {n}: {'; '.join(reasons) or '(no reasons)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
