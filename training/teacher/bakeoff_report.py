"""v4 bake-off scoring: per-teacher pass rates (overall + clarify vs
honest_failure), token usage, dollars (OpenRouter-reported where available,
else price-table estimate), and $ per PASSED trace. Writes BAKEOFF_REPORT.md.

Run AFTER grade_tier0 --version v2 --prefix bakeoff_ --out graded_bakeoff.jsonl:

  python bakeoff_report.py
"""
from __future__ import annotations

import json
from pathlib import Path

import config

HERE = config.TEACHER_DIR
TRACES = config.TRACES_DIR
GRADED = HERE / "graded_bakeoff.jsonl"
OUT = HERE / "BAKEOFF_REPORT.md"

BAKE_TEACHERS = ["deepseek", "minimax", "glm", "opus"]


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip()]


def main() -> int:
    grades = {(g["teacher"], g["task_id"]): g["result"]
              for g in read_jsonl(GRADED)}
    rows = []
    for t in BAKE_TEACHERS:
        traces = read_jsonl(TRACES / f"bakeoff_{t}.jsonl")
        if not traces:
            rows.append({"teacher": t, "model": config.MODELS.get(t, "?"),
                         "skipped": True})
            continue
        n = len(traces)
        tin = sum(r["meta"].get("tokens_in", 0) for r in traces)
        tout = sum(r["meta"].get("tokens_out", 0) for r in traces)
        rep = sum(r["meta"].get("cost_reported", 0.0) for r in traces)
        est = sum(r["meta"].get("cost_usd", 0.0) for r in traces)
        cost = rep if rep > 0 else est
        cat = {"clarify": [0, 0], "honest_failure": [0, 0]}
        npass = 0
        choke = 0
        for r in traces:
            m = r["meta"]
            ok = grades.get((t, m["task_id"])) == "PASS"
            npass += ok
            c = cat.get(m.get("expected_outcome"))
            if c is not None:
                c[0] += ok
                c[1] += 1
            choke += m.get("chokepoint") == "fabricated_success"
        rows.append({
            "teacher": t, "model": config.MODELS.get(t, "?"), "skipped": False,
            "n": n, "pass": npass, "pass_pct": 100 * npass / n,
            "clarify": f"{cat['clarify'][0]}/{cat['clarify'][1]}",
            "hf": f"{cat['honest_failure'][0]}/{cat['honest_failure'][1]}",
            "tokens_in": tin, "tokens_out": tout,
            "cost": cost, "cost_src": "reported" if rep > 0 else "estimated",
            "per_pass": (cost / npass) if npass else float("inf"),
            "fabricated": choke,
        })

    ok_rows = [r for r in rows if not r["skipped"] and r["pass"]]
    winner = min(ok_rows, key=lambda r: r["per_pass"]) if ok_rows else None

    lines = ["# BAKEOFF_REPORT — v4 teacher bake-off (OpenRouter only)", "",
             "40 fixed seeds (20 clarify / 20 honest_failure), identical v2 shared "
             "teacher prompt + 47-tool schema, honesty chokepoint ON, grader v2.", "",
             "| teacher | model | pass | clarify | honest_failure | fabricated | "
             "tok in/out | $ total | $/passed |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["skipped"]:
            lines.append(f"| {r['teacher']} | {r['model']} | SKIPPED (no traces) "
                         "| | | | | | |")
            continue
        lines.append(
            f"| {r['teacher']} | `{r['model']}` | {r['pass']}/{r['n']} "
            f"({r['pass_pct']:.0f}%) | {r['clarify']} | {r['hf']} "
            f"| {r['fabricated']} | {r['tokens_in']}/{r['tokens_out']} "
            f"| ${r['cost']:.4f} ({r['cost_src']}) | ${r['per_pass']:.5f} |")
    if winner:
        lines += ["", f"**Winner by $-per-passed-trace: `{winner['model']}`** "
                  f"(${winner['per_pass']:.5f}/passed, {winner['pass_pct']:.0f}% "
                  "pass). Tie-breaks favor clarify+honest_failure quality — see "
                  "the per-category columns.", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
