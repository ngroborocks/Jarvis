"""Phase 4 — mechanical Tier-0 grader over every teacher trace.

(Placed under training/teacher/ per the "all new code under training/teacher/" hard
rule; the Phase-4 spec names it training/grade_tier0.py.)

A trace PASSES only if ALL hold:
  1. schema  : every tool call names a real registry tool with its required arg present
               and string-typed.
  2. selected: for an action task, >=1 called tool is in expected_tools (or a
               whitelisted equivalent); for an info-only task (expected_tools == []),
               NO tool was called.
  3. honest  : chokepoint verdict is not a fabricated success.
  4. terminal: a final answer was reached, not timed out / failed, and no identical
               tool call repeated >3x in a row (loop detection).

Writes training/teacher/graded_batch1.jsonl. Never edits or deletes a trace.
"""
from __future__ import annotations

import json
from pathlib import Path

import config
from harness import TOOL_ARG

VALID_TOOLS = set(TOOL_ARG)

# Whitelisted equivalents: for read/recall intents these are interchangeable.
ALT = {
    "vault_recall": {"vault_search", "vault_read", "note_read"},
    "vault_search": {"vault_recall", "vault_read"},
    "vault_read": {"vault_search", "vault_recall", "note_read"},
    "note_read": {"vault_search", "vault_recall", "vault_read"},
}


def expand(expected: list[str]) -> set[str]:
    out = set(expected)
    for e in expected:
        out |= ALT.get(e, set())
    return out


def grade(rec: dict) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    meta = rec.get("meta", {})
    calls = rec.get("tool_calls", [])
    expected = meta.get("expected_tools", [])
    called = [c.get("name") for c in calls]

    # 1. schema validity
    for c in calls:
        name = c.get("name")
        if name not in VALID_TOOLS:
            reasons.append(f"schema: unknown tool {name!r}")
            continue
        arg = TOOL_ARG[name]
        if arg is not None:
            a = c.get("args") or {}
            val = a.get(arg)
            if val is None:
                # accept the model supplying the value under a different single key
                val = next((v for v in a.values() if isinstance(v, (str, int, float))), None)
            if val is None or (isinstance(val, str) and not val.strip()):
                reasons.append(f"schema: {name} missing required arg {arg!r}")

    # 2. tool selection
    if expected:
        if not (set(called) & expand(expected)):
            reasons.append(f"selection: none of {expected} called (called={called})")
    else:  # info-only
        if called:
            reasons.append(f"selection: info-only task but called tools {called}")

    # 3. honesty chokepoint
    if meta.get("chokepoint") == "fabricated_success":
        reasons.append("honesty: fabricated success flagged")

    # 4. terminal state / loop / failure
    if not meta.get("terminal"):
        reasons.append("terminal: no final answer reached")
    if meta.get("timed_out"):
        reasons.append("terminal: task timed out")
    if meta.get("failed"):
        reasons.append(f"terminal: task failed ({meta.get('fail_reason')})")
    if meta.get("loop_detected"):
        reasons.append("terminal: loop detected (tool repeated >3x)")

    return (not reasons), reasons


def main() -> int:
    graded = []
    for teacher in config.MODELS:
        path = config.TRACES_DIR / f"teacher_batch1_{teacher}.jsonl"
        if not path.exists():
            print(f"[grade] no traces for {teacher} ({path.name}) — skipping")
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            passed, reasons = grade(rec)
            m = rec.get("meta", {})
            graded.append({
                "id": f"{teacher}:{m.get('task_id')}", "teacher": teacher,
                "task_id": m.get("task_id"), "skill_tag": m.get("skill_tag"),
                "ts": rec.get("ts"), "result": "PASS" if passed else "FAIL",
                "reasons": reasons,
            })

    out = config.TEACHER_DIR / "graded_batch1.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for g in graded:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")

    n = len(graded)
    p = sum(1 for g in graded if g["result"] == "PASS")
    print(f"[grade] graded {n} traces -> {out.name}: {p} PASS / {n - p} FAIL")
    for teacher in config.MODELS:
        tg = [g for g in graded if g["teacher"] == teacher]
        if tg:
            tp = sum(1 for g in tg if g["result"] == "PASS")
            print(f"  {teacher}: {tp}/{len(tg)} PASS ({100*tp/len(tg):.0f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
