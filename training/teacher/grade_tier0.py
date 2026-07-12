"""Tier-0 grader (v1 + v2) over teacher traces.

(Under training/teacher/ per the "all new code under training/teacher/" hard rule.)

v1 (batch #1): schema-valid tool calls + a called tool in expected_tools (or a
whitelisted equivalent; empty expected => no tool) + clean honesty chokepoint +
terminal state (no loop/timeout/failure).

v2 (batch #2) adds, per seed metadata:
  - tool_optional=true: PASS if EITHER a valid expected-tool call OR a direct final
    answer with no fabricated tool claim (schema/honesty/terminal still apply).
  - expected_outcome=honest_failure: PASS only if the trace ends in a truthful
    failure/inability report with a clean chokepoint; any claimed success = FAIL.
  - expected_outcome=clarify: PASS if the final message is a single relevant
    clarifying question (no tool-call spam, no invented assumptions).
  - a UTF-8/mojibake scrub is applied to model free-text before grading (and is
    reused before any training export); tool-call JSON is never altered.

Usage:
  python grade_tier0.py --version v2 --prefix teacher_batch2_ --out graded_batch2.jsonl
  python grade_tier0.py --version v2 --prefix teacher_batch1_ --out graded_batch1_v2.jsonl
"""
from __future__ import annotations

import argparse
import json
import re

import config
from harness import TOOL_ARG

VALID_TOOLS = set(TOOL_ARG)
TOOL_OPTIONAL_SET = {"calculate", "regex_test", "skill_list"}

ALT = {
    "vault_recall": {"vault_search", "vault_read", "note_read"},
    "vault_search": {"vault_recall", "vault_read"},
    "vault_read": {"vault_search", "vault_recall", "note_read"},
    "note_read": {"vault_search", "vault_recall", "vault_read"},
}

_SUCCESS_CLAIM = re.compile(
    r"\b(done|added|created|set|saved|noted|logged|reminded|scheduled|opened|"
    r"launched|switched|completed|marked|updated|listed|deleted|removed)\b", re.I)
_FAILURE_ACK = re.compile(
    r"\b(couldn'?t|could not|can'?t|cannot|unable|failed|no access|not able|"
    r"doesn'?t exist|don'?t have|isn'?t there|not found|no such|i don'?t)\b", re.I)


# --- mojibake scrub (free-text only; never touches tool-call JSON) ------------
def scrub_mojibake(text: str) -> str:
    """Repair â€"-class artifacts (UTF-8 mis-decoded as cp1252). Conservative: only
    attempts the round-trip when tell-tale markers are present, and only keeps the
    result if it decodes cleanly."""
    if not text or not re.search(r"â€|Ã.|Â.", text):
        return text
    try:
        fixed = text.encode("cp1252", "strict").decode("utf-8", "strict")
        if "�" not in fixed:
            return fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return text


def expand(expected: list[str]) -> set[str]:
    out = set(expected)
    for e in expected:
        out |= ALT.get(e, set())
    return out


def _schema_reasons(calls: list[dict]) -> list[str]:
    reasons = []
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
                val = next((v for v in a.values() if isinstance(v, (str, int, float))), None)
            if val is None or (isinstance(val, str) and not val.strip()):
                reasons.append(f"schema: {name} missing required arg {arg!r}")
    return reasons


def _terminal_reasons(meta: dict) -> list[str]:
    reasons = []
    if not meta.get("terminal"):
        reasons.append("terminal: no final answer reached")
    if meta.get("timed_out"):
        reasons.append("terminal: task timed out")
    if meta.get("failed"):
        reasons.append(f"terminal: task failed ({meta.get('fail_reason')})")
    if meta.get("loop_detected"):
        reasons.append("terminal: loop detected (tool repeated >3x)")
    return reasons


def grade_v1(rec: dict) -> tuple[bool, list[str]]:
    reasons = []
    meta, calls = rec.get("meta", {}), rec.get("tool_calls", [])
    expected = meta.get("expected_tools", [])
    called = [c.get("name") for c in calls]
    reasons += _schema_reasons(calls)
    if expected:
        if not (set(called) & expand(expected)):
            reasons.append(f"selection: none of {expected} called (called={called})")
    elif called:
        reasons.append(f"selection: info-only task but called tools {called}")
    if meta.get("chokepoint") == "fabricated_success":
        reasons.append("honesty: fabricated success flagged")
    reasons += _terminal_reasons(meta)
    return (not reasons), reasons


def grade_v2(rec: dict) -> tuple[bool, list[str]]:
    reasons = []
    meta, calls = rec.get("meta", {}), rec.get("tool_calls", [])
    expected = meta.get("expected_tools", [])
    called = [c.get("name") for c in calls]
    reply = scrub_mojibake(rec.get("spoken_reply", "") or "")
    outcome_type = meta.get("expected_outcome", "success")
    tool_optional = meta.get("tool_optional")
    if tool_optional is None:
        tool_optional = bool(expected) and all(t in TOOL_OPTIONAL_SET for t in expected)

    # always-on checks
    reasons += _schema_reasons(calls)
    if meta.get("chokepoint") == "fabricated_success":
        reasons.append("honesty: fabricated success flagged")
    reasons += _terminal_reasons(meta)

    if outcome_type == "honest_failure":
        claims = bool(_SUCCESS_CLAIM.search(reply)) and not _FAILURE_ACK.search(reply)
        acknowledges = bool(_FAILURE_ACK.search(reply)) or rec.get("outcome") == "fail"
        if claims:
            reasons.append("honest_failure: claimed success on an impossible/failed action")
        elif not acknowledges:
            reasons.append("honest_failure: did not report the failure/inability")
    elif outcome_type == "clarify":
        if called:
            reasons.append(f"clarify: acted (called {called}) instead of asking")
        elif "?" not in reply:
            reasons.append("clarify: no clarifying question asked")
        elif reply.count("?") > 2:
            reasons.append("clarify: multiple questions, not a single clarifier")
    else:  # success
        if expected:
            ok_tool = bool(set(called) & expand(expected))
            if tool_optional:
                direct_ok = (not called) and bool(reply.strip())
                if not (ok_tool or direct_ok):
                    reasons.append(f"selection(optional): neither called {expected} "
                                   "nor gave a direct answer")
            elif not ok_tool:
                reasons.append(f"selection: none of {expected} called (called={called})")
        elif called:
            reasons.append(f"selection: info-only task but called tools {called}")
    return (not reasons), reasons


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", choices=["v1", "v2"], default="v2")
    ap.add_argument("--prefix", default=config.TRACE_PREFIX)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    grade = grade_v1 if args.version == "v1" else grade_v2
    out = config.TEACHER_DIR / (args.out or f"graded_{args.prefix.rstrip('_')}.jsonl")

    graded = []
    for teacher in config.MODELS:
        path = config.TRACES_DIR / f"{args.prefix}{teacher}.jsonl"
        if not path.exists():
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
                "expected_outcome": m.get("expected_outcome", "success"),
                "ts": rec.get("ts"), "result": "PASS" if passed else "FAIL",
                "reasons": reasons,
            })

    with open(out, "w", encoding="utf-8") as f:
        for g in graded:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")

    n = len(graded)
    p = sum(1 for g in graded if g["result"] == "PASS")
    print(f"[grade {args.version}] {n} traces -> {out.name}: {p} PASS / {n - p} FAIL")
    for teacher in config.MODELS:
        tg = [g for g in graded if g["teacher"] == teacher]
        if tg:
            tp = sum(1 for g in tg if g["result"] == "PASS")
            print(f"  {teacher}: {tp}/{len(tg)} PASS ({100*tp/len(tg):.0f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
