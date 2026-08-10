"""
Human-grading review CLI:  python -m experiments.council.review [path]

Prints candidate traces in BATCHES of 10-20 (one summary line each) and lets the
HUMAN mark each good / bad / skip (+ optional notes); the verdict is written back
into the record. This is dataset curation — the human is the success grader.

A model NEVER decides good/bad here. The only automated help is a MECHANICAL
pre-sort: records whose mechanical_verified is False are flagged as obvious
failures to consider skipping — clearly labelled, advisory only, the human still
decides. (No model-as-judge: that would poison the dataset.)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import config, trace

_BATCH_MIN, _BATCH_MAX, _BATCH_DEFAULT = 10, 20, 15


def load_records(path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out: list[dict] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def write_records(path, records) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def batches(records, size: int = _BATCH_DEFAULT):
    size = max(_BATCH_MIN, min(_BATCH_MAX, size))
    for i in range(0, len(records), size):
        yield records[i:i + size]


def presort_flag(rec: dict) -> str:
    """MECHANICAL pre-sort ONLY (never a model judging success). Flags records
    that a real check already proved failed, so the human can skip fast."""
    if rec.get("mechanical_verified") is False:
        return "PRESORT: mechanical FAILURE — candidate to skip (human decides)"
    return ""


def format_summary(rec: dict) -> str:
    mv = {True: "PASS", False: "FAIL", None: "n/a"}.get(rec.get("mechanical_verified"), "n/a")
    verdict = rec.get("verdict") or "-"
    return (f"[{rec.get('id', '????????')}] mech={mv} verdict={verdict} | "
            f"{rec.get('one_line_summary', '')}")


def apply_verdict(rec: dict, verdict: str, notes: str = "") -> dict:
    """Write a HUMAN verdict onto a record (good/bad/skip). Unknown input leaves
    the verdict unchanged; notes are always recorded if provided."""
    v = (verdict or "").strip().lower()
    if v in ("g", "good"):
        rec["verdict"] = "good"
    elif v in ("b", "bad"):
        rec["verdict"] = "bad"
    elif v in ("s", "skip"):
        rec["verdict"] = "skip"
    if notes:
        rec["notes"] = notes
    return rec


def run_review(path, *, input_fn=input, print_fn=print,
               batch_size: int = _BATCH_DEFAULT) -> int:
    """Interactive batch-grading loop. input_fn/print_fn are injectable so this
    is testable. Returns the number of records given a verdict."""
    records = load_records(path)
    if not records:
        print_fn(f"No trace records found at {path}.")
        return 0
    graded = 0
    for bi, batch in enumerate(batches(records, batch_size), 1):
        print_fn(f"\n=== Batch {bi} ({len(batch)} records) ===")
        for rec in batch:
            flag = presort_flag(rec)
            print_fn(format_summary(rec) + (f"   << {flag}" if flag else ""))
        print_fn("Grade each: good / bad / skip  (prefix notes with 'notes:')")
        for rec in batch:
            ans = input_fn(f"[{rec.get('id')}] good/bad/skip? ").strip()
            if not ans:
                continue
            notes = ""
            if ans.lower().startswith("notes:"):
                notes = ans.split(":", 1)[1].strip()
                ans = input_fn(f"[{rec.get('id')}] good/bad/skip? ").strip()
            else:
                parts = ans.split(" ", 1)
                ans, notes = parts[0], (parts[1].strip() if len(parts) > 1 else "")
            apply_verdict(rec, ans, notes)
            if rec.get("verdict"):
                graded += 1
        write_records(path, records)          # persist after each batch
    print_fn(f"\nGraded {graded} record(s). Saved to {path}.")
    return graded


def main(argv=None) -> int:
    if not config.enabled():
        print("JARVIS_COUNCIL is off. Set JARVIS_COUNCIL=1 to use the review tool.")
        return 1
    argv = list(sys.argv[1:] if argv is None else argv)
    path = Path(argv[0]) if argv else trace.default_path()
    run_review(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
