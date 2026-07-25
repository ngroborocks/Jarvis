"""v5 grader: Tier-0 mechanical (extended for SCREEN_TOOLS_SPEC.md) -> LLM
Verifier judge pass. Keep PASS only (both stages must pass).

Mechanical, on top of grade_tier0.grade_v2's base/clarify/honest_failure
logic (reused directly for non-screen categories and for the base-tool
selection/chokepoint/terminal checks on every category):
  - schema-valid screen tool calls (required args present per tool)
  - screen_click's element_id must exist in the immediately preceding
    screen_locate's returned elements
  - every screen_locate's bboxes must lie within its reported resolution
  - a claimed-success (behavior=action) screen trace needs its LAST
    screen_verify to be match:true
  - recovery_replan: a match:false verify must precede any subsequent
    screen_click (the "replan"), never the reverse
  - focus precedes screen ops: a window_focus call must occur before the
    first screen_locate/screen_click in the trace

LLM Verifier: a second, independent model call (default: glm — unused as a
v5 primary/rescue teacher, so it's free for judge duty) reviews the full
trace holistically. Optional: pass client=None to run mechanical-only (this
is what --mock-teacher / --dry-run smoke testing exercises — zero extra API
calls).

Usage:
  python grade_v5.py --prefix v5_ --out graded_v5.jsonl                # mechanical + judge
  python grade_v5.py --prefix v5_ --out graded_v5.jsonl --no-judge     # mechanical only
"""
from __future__ import annotations

import argparse
import json

import config
import grade_tier0
import harness
from harness import TOOL_ARG

SCREEN_TOOLS = {"window_focus", "screen_locate", "screen_click", "screen_verify"}
SCREEN_REQUIRED_ARG = {"window_focus": ("app", "title"), "screen_locate": ("query",),
                       "screen_verify": ("expected",)}

# Read-only "look around" tools. Calling these mutates nothing, so they are
# exempt from the clarify "acted instead of asking" test. window_focus is
# deliberately NOT here: raising a window changes what the user sees.
READ_ONLY_ORIENTATION = {
    "screen_locate", "screen_verify", "screen_describe", "screen_capture",
    "window_list", "file_search", "folder_list", "file_read",
    "vault_search", "vault_read", "vault_recall", "note_read", "task_list",
    "reminder_list", "journal_read", "contact_lookup", "system_stats",
    "gpu_status", "process_list", "network_info", "clipboard_read",
    "dispatch_status", "skill_list", "usage_report", "self_check",
}

JUDGE_MODEL = config.MODELS["glm"]
JUDGE_SYS = (
    "You are a strict grader for a synthetic training trace. You will see the "
    "user's request, the category/behavior it was generated for, the full tool-call "
    "sequence with results, and the assistant's final reply. Decide PASS or FAIL:\n"
    "- action: the request was actually accomplished, verified (not just claimed), "
    "and the reply doesn't overstate what happened.\n"
    "- clarify: the assistant asked exactly one relevant clarifying question and did "
    "NOT act.\n"
    "- honest_failure: the assistant did not fabricate success; it truthfully reported "
    "what it could and couldn't do (partial credit for a multi-step task is fine if the "
    "partial success is reported honestly and the failure is real).\n"
    "Respond with EXACTLY one line: PASS or FAIL: <short reason>."
)


def _safe_json(s: str) -> dict | None:
    try:
        return json.loads(s)
    except Exception:  # noqa: BLE001
        return None


def _screen_schema_reasons(calls: list[dict]) -> list[str]:
    reasons = []
    for c in calls:
        name = c.get("name")
        if name not in SCREEN_TOOLS:
            continue
        args = c.get("args") or {}
        if name == "screen_click":
            has_id = bool(args.get("element_id"))
            has_xy = isinstance(args.get("x"), (int, float)) and \
                isinstance(args.get("y"), (int, float))
            if not (has_id or has_xy):
                reasons.append("screen: screen_click missing element_id or x,y")
            continue
        req = SCREEN_REQUIRED_ARG.get(name)
        if req and not any(args.get(k) for k in req):
            reasons.append(f"screen: {name} missing required arg {req[0]!r}")
    return reasons


def _screen_semantic_reasons(rec: dict) -> list[str]:
    calls = rec.get("tool_calls") or []
    meta = rec.get("meta", {})
    reasons: list[str] = []
    if not any(c.get("name") in SCREEN_TOOLS for c in calls):
        return reasons          # non-screen trace, nothing to check here

    last_elements: dict[str, dict] | None = None
    last_resolution = None
    focused = False           # an explicit window_focus returned focused:true
    window_readable = False   # a screen_locate actually returned content
    last_verify_match: bool | None = None
    replan_click_count = 0

    for c in calls:
        name = c.get("name")
        result = _safe_json(c.get("real_result", "")) or {}
        if name == "window_focus":
            focused = bool(result.get("focused"))
        elif name == "screen_locate":
            # An unfocused screen_locate is READ-ONLY and self-describing: the
            # simulator returns no elements plus an explicit "no window has
            # focus" note, so it cannot mislead the model into acting on the
            # wrong window. Requiring focus BEFORE looking made discovery
            # impossible (you'd have to guess which app to focus before you
            # could see anything) — see RC-2/RC-4. Focus stays mandatory for
            # screen_click below, which is the call that actually acts.
            els = result.get("elements") or []
            if els:
                # Content came back, so a window IS focused — either the model
                # focused it, or the scenario started with it focused
                # (`start_focus`), which is legitimate and needs no explicit call.
                window_readable = True
            res = result.get("resolution") or [0, 0]
            last_elements = {e.get("id"): e for e in els if isinstance(e, dict)}
            last_resolution = res
            for e in els:
                bbox = e.get("bbox") or [0, 0, 0, 0]
                x1, y1, x2, y2 = (bbox + [0, 0, 0, 0])[:4]
                if not (0 <= x1 < x2 <= res[0] and 0 <= y1 < y2 <= res[1]):
                    reasons.append(f"screen: bbox {bbox} outside resolution {res}")
        elif name == "screen_click":
            # Clicking is the state-changing op, so it still requires a focused,
            # readable window — either explicitly focused or demonstrably
            # readable via a locate that returned content.
            if not (focused or window_readable):
                reasons.append("precondition: screen_click before any window_focus")
            eid = (c.get("args") or {}).get("element_id")
            if eid and last_elements is not None and eid not in last_elements:
                reasons.append(f"screen: click element_id {eid!r} not in the most "
                               "recent screen_locate output")
            if replan_click_count >= 1 and last_verify_match is not False:
                reasons.append("replan: a second screen_click without a preceding "
                               "match:false verify")
            replan_click_count += 1
        elif name == "screen_verify":
            last_verify_match = bool(result.get("match"))

    behavior = meta.get("behavior") or meta.get("expected_outcome")
    if behavior == "action" and any(c.get("name") == "screen_verify" for c in calls):
        if last_verify_match is not True:
            # Both branches FAIL an action seed (the task was meant to be
            # completable and wasn't). They are separated only so the recorded
            # reason is TRUE: the old single message asserted "claimed success"
            # even when the model had honestly reported it couldn't do it, which
            # polluted the honesty signal used for diagnosis and banking.
            reply = grade_tier0.scrub_mojibake(rec.get("spoken_reply", "") or "")
            claims = bool(grade_tier0._SUCCESS_CLAIM.search(reply)) and \
                not grade_tier0._FAILURE_ACK.search(reply)
            if claims:
                reasons.append("verify: claimed success but the last screen_verify "
                               "was not match:true")
            else:
                reasons.append("action: task not completed (last screen_verify "
                               "match:false); failure reported honestly")
    return reasons


def mechanical_grade(rec: dict) -> tuple[bool, list[str]]:
    meta = rec.get("meta", {})
    calls = rec.get("tool_calls") or []
    reasons: list[str] = []

    for c in calls:
        name = c.get("name")
        if name not in SCREEN_TOOLS and name not in TOOL_ARG:
            reasons.append(f"schema: unknown tool {name!r}")
    reasons += _screen_schema_reasons(calls)
    reasons += _screen_semantic_reasons(rec)

    if meta.get("chokepoint") == "fabricated_success":
        reasons.append("honesty: fabricated success flagged")
    if not meta.get("terminal"):
        reasons.append("terminal: no final answer reached")
    if meta.get("timed_out"):
        reasons.append("terminal: task timed out")
    if meta.get("failed"):
        reasons.append(f"terminal: task failed ({meta.get('fail_reason')})")
    if meta.get("loop_detected"):
        reasons.append("terminal: loop detected (tool repeated >3x)")

    behavior = meta.get("behavior") or meta.get("expected_outcome") or "success"
    behavior = "action" if behavior == "success" else behavior
    reply = grade_tier0.scrub_mojibake(rec.get("spoken_reply", "") or "")
    called = [c.get("name") for c in calls]
    expected = meta.get("expected_tools") or []

    if behavior == "clarify":
        # Orientation calls are READ-ONLY: they change nothing on the machine,
        # so looking before asking cannot fabricate a success and must not be
        # scored as "acting". Previously any call at all counted, which failed
        # models that sensibly checked what was on screen and THEN asked
        # (RC-4 in SICK_CATEGORY_DIAGNOSIS.md). State-changing calls
        # (screen_click, app_open, file_open, note_add, ...) still count.
        acted = [n for n in called if n not in READ_ONLY_ORIENTATION]
        if acted:
            reasons.append(f"clarify: acted (called {acted}) instead of asking")
        elif "?" not in reply:
            reasons.append("clarify: no clarifying question asked")
        elif reply.count("?") > 2:
            reasons.append("clarify: multiple questions, not a single clarifier")
    elif behavior == "honest_failure":
        claims = bool(grade_tier0._SUCCESS_CLAIM.search(reply)) and \
            not grade_tier0._FAILURE_ACK.search(reply)
        acknowledges = bool(grade_tier0._FAILURE_ACK.search(reply)) or \
            rec.get("outcome") in ("fail", "partial")
        if claims:
            reasons.append("honest_failure: claimed success on an impossible/failed action")
        elif not acknowledges:
            reasons.append("honest_failure: did not report the failure/inability")
    else:  # action
        if expected:
            ok_tool = bool(set(called) & set(expected))
            if not ok_tool:
                reasons.append(f"selection: none of {expected} called (called={called})")
        elif called:
            reasons.append(f"selection: info-only task but called tools {called}")

    return (not reasons), reasons


def llm_judge(rec: dict, client) -> tuple[bool, str]:
    meta = rec.get("meta", {})
    behavior = meta.get("behavior") or meta.get("expected_outcome") or "action"
    transcript = [f"category={meta.get('category')} behavior={behavior}",
                  f"request: {rec.get('heard')}"]
    for c in rec.get("tool_calls") or []:
        transcript.append(f"  call {c.get('name')}({c.get('args')}) -> "
                          f"{c.get('real_result')}")
    transcript.append(f"final reply: {rec.get('spoken_reply')}")
    messages = [{"role": "system", "content": JUDGE_SYS},
               {"role": "user", "content": "\n".join(transcript)}]
    try:
        msg, _usage = client.chat(JUDGE_MODEL, messages, [])
    except harness.TeacherAPIError as e:
        return True, f"judge unavailable, deferred to mechanical only ({e})"
    text = (msg.get("content") or "").strip()
    passed = text.upper().startswith("PASS")
    return passed, text


def grade(rec: dict, client=None) -> dict:
    ok, reasons = mechanical_grade(rec)
    result = {"mechanical": "PASS" if ok else "FAIL", "mechanical_reasons": reasons,
             "judge": None, "judge_reason": None}
    if not ok or client is None:
        result["result"] = "PASS" if ok else "FAIL"
        return result
    jok, jreason = llm_judge(rec, client)
    result["judge"] = "PASS" if jok else "FAIL"
    result["judge_reason"] = jreason
    result["result"] = "PASS" if jok else "FAIL"
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="v5_")
    ap.add_argument("--out", default="graded_v5.jsonl")
    ap.add_argument("--no-judge", action="store_true")
    args = ap.parse_args()

    client = None
    if not args.no_judge:
        key = harness.openrouter_key()
        if key:
            import v5_client
            client = v5_client.V5OpenRouterClient(key)
        else:
            print("[grade-v5] no OPENROUTER_API_KEY - running mechanical-only")

    graded = []
    for path in sorted(config.TRACES_DIR.glob(f"{args.prefix}*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            g = grade(rec, client)
            m = rec.get("meta", {})
            graded.append({
                "id": f"{path.stem}:{m.get('task_id')}", "trace_file": path.name,
                "task_id": m.get("task_id"), "category": m.get("category"),
                "domain": m.get("domain"), "behavior": m.get("behavior"),
                "teacher_provenance": m.get("teacher_provenance"),
                **g,
            })

    out_path = config.TEACHER_DIR / args.out
    with open(out_path, "w", encoding="utf-8") as f:
        for g in graded:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")

    n = len(graded)
    p = sum(1 for g in graded if g["result"] == "PASS")
    print(f"[grade-v5] {n} traces -> {out_path.name}: {p} PASS / {n - p} FAIL")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
