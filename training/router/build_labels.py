"""Derive the director's training labels from the 150-task bake-off results.

    python build_labels.py            # writes router_labels.jsonl + LABELS_REPORT.md
    python build_labels.py --dry-run  # print the class balance only

Source of truth is the raw per-task result files written by
training/eval/run_eval.py (results_bakeoff_*.jsonl), re-graded here with the
same strict grader bakeoff_report.py uses (grade_tier0.grade_v2, with
required_args back-filled from the holdout) so a label agrees with
BAKEOFF_RESULTS.md, never with the older PASS/FAIL stamped in the file.

Label = the cheapest cascade tier that passed the task:

  trivial       qwen3:1.7b (the micro tier) passed
  standard      1.7b failed; qwen3:8b (fast tier) or a 30B fine-tune
                (jarvis-brain-v4-30b / jarvis-brain-v5-30b) passed
  long-horizon  no local tier candidate passed -> the escalation cases

Label strings match router.BUCKETS ("long-horizon", hyphenated) so the head
can load them unchanged; router.normalize_bucket accepts "long_horizon" too.

The stock qwen3:30b-a3b, hermes3:8b and llama3.1:8b results are recorded per
row (candidates_passed) but do not drive the label: stock 30B is not a
fine-tune and the other two are not cascade tiers. The report says how many
rows would change if stock 30B counted as the standard tier.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRAINING = HERE.parent
EVAL = TRAINING / "eval"
sys.path.insert(0, str(TRAINING / "teacher"))
import grade_tier0  # noqa: E402

HOLDOUT = EVAL / "golden_holdout.jsonl"
OUT = HERE / "router_labels.jsonl"
REPORT = HERE / "LABELS_REPORT.md"

# candidate tag -> raw result file (the seven bake-off runs of 2026-09-07)
RESULT_FILES = {
    "qwen3:1.7b": "results_bakeoff_qwen3_1p7b.jsonl",
    "qwen3:8b": "results_bakeoff_qwen3_8b.jsonl",
    "jarvis-brain-v4-30b": "results_bakeoff_v4_30b.jsonl",
    "jarvis-brain-v5-30b": "results_bakeoff_v5_30b.jsonl",
    "qwen3:30b-a3b": "results_bakeoff_stock30b.jsonl",
    "hermes3:8b": "results_bakeoff_hermes3_8b.jsonl",
    "llama3.1:8b": "results_bakeoff_llama31_8b.jsonl",
}
MICRO = ("qwen3:1.7b",)
STANDARD = ("qwen3:8b", "jarvis-brain-v4-30b", "jarvis-brain-v5-30b")
LABELS = ("trivial", "standard", "long-horizon")
MIN_PER_CLASS = 15          # below this the head cannot learn the class


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def regrade(recs: list[dict], holdout: dict[str, dict]) -> dict[str, bool]:
    """task_id -> passed, graded exactly as bakeoff_report.score does."""
    out = {}
    for r in recs:
        m = r["meta"]
        m.setdefault("required_args", holdout.get(m["task_id"], {}).get("required_args"))
        ok, _ = grade_tier0.grade_v2(r)
        out[m["task_id"]] = bool(ok)
    return out


def derive_label(passed: dict[str, bool]) -> str:
    if any(passed.get(c) for c in MICRO):
        return "trivial"
    if any(passed.get(c) for c in STANDARD):
        return "standard"
    return "long-horizon"


def build(holdout_path: Path = HOLDOUT, eval_dir: Path = EVAL) -> list[dict]:
    tasks = _load_jsonl(holdout_path)
    holdout = {t["id"]: t for t in tasks}
    grades = {cand: regrade(_load_jsonl(eval_dir / fn), holdout)
              for cand, fn in RESULT_FILES.items()}
    rows = []
    for t in tasks:
        passed = {cand: g.get(t["id"], False) for cand, g in grades.items()}
        missing = [c for c, g in grades.items() if t["id"] not in g]
        if missing:
            raise SystemExit(f"{t['id']}: no result row for {missing}")
        rows.append({
            "task_id": t["id"],
            "prompt": t["prompt"],
            "label": derive_label(passed),
            "candidates_passed": sorted(c for c, ok in passed.items() if ok),
            "expected_outcome": t.get("expected_outcome"),
            "skill_tag": t.get("skill_tag"),
            "tier_hint": t.get("tier_hint"),
            "source": "bakeoff-2026-09-07/grade_v2",
        })
    return rows


def summarize(rows: list[dict]) -> dict:
    balance = Counter(r["label"] for r in rows)
    by_outcome = {lab: Counter(r["expected_outcome"] for r in rows if r["label"] == lab)
                  for lab in LABELS}
    # sensitivity: stock 30B counted as a standard-tier candidate
    flips = sum(1 for r in rows if r["label"] == "long-horizon"
                and "qwen3:30b-a3b" in r["candidates_passed"])
    thin = [lab for lab in LABELS if balance.get(lab, 0) < MIN_PER_CLASS]
    return {"n": len(rows), "balance": {lab: balance.get(lab, 0) for lab in LABELS},
            "by_outcome": {k: dict(v) for k, v in by_outcome.items()},
            "stock30b_would_flip_long_horizon_to_standard": flips,
            "thin_classes": thin}


def write_report(rows: list[dict], s: dict) -> None:
    L = ["# Director training labels — from the 150-task bake-off", "",
         "Source: `training/eval/results_bakeoff_*.jsonl` (run_eval.py raw rows, "
         "2026-09-07), re-graded with `grade_tier0.grade_v2` + holdout "
         "`required_args`, exactly as `bakeoff_report.py` scores BAKEOFF_RESULTS.md.",
         "", "Label = cheapest tier that passed: trivial = qwen3:1.7b passed; "
         "standard = 1.7b failed, qwen3:8b or a 30B fine-tune (v4/v5) passed; "
         "long-horizon = none of those passed.", "",
         "## Class balance", "", "| label | n | of 150 |", "|---|---|---|"]
    for lab in LABELS:
        n = s["balance"][lab]
        L.append(f"| {lab} | {n} | {100 * n / s['n']:.1f}% |")
    L += ["", "## Label × expected behaviour", "",
          "| label | success | clarify | honest_failure |", "|---|---|---|---|"]
    for lab in LABELS:
        c = s["by_outcome"][lab]
        L.append(f"| {lab} | {c.get('success', 0)} | {c.get('clarify', 0)} | "
                 f"{c.get('honest_failure', 0)} |")
    L += ["", "## Limitations", ""]
    if s["thin_classes"]:
        L.append(f"- **Thin classes: {', '.join(s['thin_classes'])}** — under "
                 f"{MIN_PER_CLASS} examples. A head cannot learn a class from that "
                 "few rows; treat any cross-validated score on it as noise.")
    else:
        L.append(f"- Every class has at least {MIN_PER_CLASS} examples.")
    L.append(f"- Sensitivity: counting stock `qwen3:30b-a3b` as a standard-tier "
             f"candidate would move {s['stock30b_would_flip_long_horizon_to_standard']} "
             "long-horizon rows to standard. The label follows the dispatch rule "
             "(8B or a 30B fine-tune), so those rows stay long-horizon.")
    L.append("- The labels come from one run per candidate at temperature 0.3, so "
             "a single lucky/unlucky sample sets the label for that task. This is "
             "bootstrap data, not ground truth.")
    L.append("- `long-horizon` here means *no local candidate passed*, which mixes "
             "genuinely long-horizon tasks with tasks every model simply got wrong "
             "(mostly clarify / honest_failure behaviours). The director learns "
             "'escalate', not 'many steps'.")
    L += ["", "## Long-horizon rows", "", "| task | behaviour | prompt |", "|---|---|---|"]
    for r in rows:
        if r["label"] == "long-horizon":
            L.append(f"| {r['task_id']} | {r['expected_outcome']} | {r['prompt'][:90]} |")
    REPORT.write_text("\n".join(L) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    rows = build()
    s = summarize(rows)
    print(json.dumps(s, indent=2))
    if args.dry_run:
        return 0
    with OUT.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    write_report(rows, s)
    print(f"wrote {OUT} ({len(rows)} rows) and {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
