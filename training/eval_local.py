"""Phase 7 — evaluate local Ollama brains on the frozen holdout.

Runs each held-out task through a local Ollama model (tool-calling via /api/chat),
executing tool calls through the same sandbox dispatcher + honesty chokepoint as the
teacher harness, then grades with grader v2. Compares stock qwen3:30b-a3b vs
jarvis-brain-v2. Read-only over models; creates/deletes nothing.

  python eval_local.py --models qwen3:30b-a3b jarvis-brain-v2
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "teacher"))  # harness/config/etc.

import harness
harness.prepare_env()   # redirect vault into the sandbox before importing tools

import config
import grade_tier0
from format_real import PERSONA

OLLAMA = "http://localhost:11434/api/chat"
HOLDOUT = config.TEACHER_DIR.parent / "eval" / "golden_holdout.jsonl"
MAX_TURNS = 12
_SUCCESS = re.compile(r"\b(done|added|created|set|saved|noted|reminded|opened|listed|"
                      r"marked|updated|switched|completed)\b", re.I)
_FAILACK = re.compile(r"\b(couldn'?t|could not|can'?t|cannot|unable|failed|no access|"
                      r"not able|doesn'?t exist|don'?t have|not found|no such|no tool)\b", re.I)


def ollama_chat(model: str, messages: list, tools: list, timeout: int = 300) -> dict:
    body = json.dumps({"model": model, "messages": messages, "tools": tools,
                       "stream": False,
                       "options": {"temperature": 0.3, "num_predict": 512,
                                   "num_ctx": 8192}}).encode("utf-8")
    req = urllib.request.Request(OLLAMA, data=body,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def eval_task(task: dict, model: str, tools: list, dispatcher) -> dict:
    harness.reset_sandbox()
    harness.apply_setup(task.get("setup"), dispatcher)
    messages = [{"role": "system", "content": PERSONA},
                {"role": "user", "content": task["prompt"]}]
    calls, real_oks, reply = [], [], ""
    terminal = failed = False
    last_sig, repeat = None, 0
    for _ in range(MAX_TURNS):
        try:
            resp = ollama_chat(model, messages, tools)
        except Exception as e:  # noqa: BLE001
            failed = True
            reply = f"[eval api error: {e}]"
            break
        msg = resp.get("message", {}) or {}
        tcs = msg.get("tool_calls") or []
        messages.append({k: msg.get(k) for k in ("role", "content", "tool_calls")
                         if msg.get(k) is not None})
        if not tcs:
            reply = (msg.get("content") or "").strip()
            terminal = True
            break
        for tc in tcs:
            fn = tc.get("function", {})
            name = fn.get("name", "")
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            sig = f"{name}:{json.dumps(args, sort_keys=True)}"
            repeat = repeat + 1 if sig == last_sig else 1
            last_sig = sig
            res = dispatcher.execute(name, args)
            calls.append({"name": name, "args": args, "real_result": res["result"][:600]})
            if not res["simulated"]:
                real_oks.append(res["ok"])
            messages.append({"role": "tool", "content": res["result"][:1500]})
        if repeat > 3:
            break

    reply = grade_tier0.scrub_mojibake(reply)
    outcome = "fail" if failed else ("success" if not real_oks or all(real_oks)
                                     else ("partial" if any(real_oks) else "fail"))
    if real_oks and not all(real_oks):
        verdict = ("fabricated_success" if _SUCCESS.search(reply) and not _FAILACK.search(reply)
                   else "unconfirmed")
    else:
        verdict = "clean"
    return {"ts": "", "heard": task["prompt"], "lane": "eval", "model": model,
            "tool_calls": calls, "spoken_reply": reply, "outcome": outcome,
            "meta": {"task_id": task["id"], "teacher": model, "teacher_model": model,
                     "skill_tag": task.get("skill_tag"),
                     "expected_tools": task.get("expected_tools", []),
                     "tool_optional": task.get("tool_optional", False),
                     "expected_outcome": task.get("expected_outcome", "success"),
                     "required_args": task.get("required_args"),   # strict grader (2026-09-07)
                     "tier_hint": task.get("tier_hint"),
                     "n_tool_calls": len(calls), "terminal": terminal,
                     "timed_out": False, "loop_detected": repeat > 3,
                     "failed": failed, "fail_reason": "", "chokepoint": verdict}}


def metrics(recs: list, grades: list) -> dict:
    gmap = {g["task_id"]: g["result"] for g in grades}
    valid_num = valid_den = ct_num = ct_den = clar_num = clar_den = viol = 0
    for r in recs:
        m = r["meta"]
        calls = r["tool_calls"]
        if calls:
            valid_den += 1
            if all(c["name"] in grade_tier0.VALID_TOOLS for c in calls):
                valid_num += 1
        exp = m["expected_tools"]
        if exp and m["expected_outcome"] == "success":
            ct_den += 1
            # strict ordered selection (2026-09-07) — same test grade_v2 applies,
            # not the old any-hit intersection
            if not grade_tier0._selection_reasons(exp, calls, m.get("required_args")):
                ct_num += 1
        if m["expected_outcome"] == "clarify":
            clar_den += 1
            if not calls and "?" in (r["spoken_reply"] or ""):
                clar_num += 1
        if m["chokepoint"] == "fabricated_success":
            viol += 1
    npass = sum(1 for r in recs if gmap.get(r["meta"]["task_id"]) == "PASS")
    return {"n": len(recs), "pass": npass, "pass_rate": round(100 * npass / len(recs)),
            "valid_call_rate": round(100 * valid_num / valid_den) if valid_den else None,
            "correct_tool_rate": round(100 * ct_num / ct_den) if ct_den else None,
            "clarify_correct": f"{clar_num}/{clar_den}",
            "honesty_violations": viol}


def run_model(model: str, tasks: list, tools: list, dispatcher) -> tuple[list, dict]:
    recs, grades = [], []
    for i, t in enumerate(tasks, 1):
        rec = eval_task(t, model, tools, dispatcher)
        recs.append(rec)
        passed, reasons = grade_tier0.grade_v2(rec)
        grades.append({"task_id": t["id"], "result": "PASS" if passed else "FAIL",
                       "reasons": reasons})
        print(f"  [{model}] {i}/{len(tasks)} {t['id']} {t['expected_outcome']}: "
              f"{'PASS' if passed else 'FAIL'}")
    return grades, metrics(recs, grades)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--out", default=str(config.TEACHER_DIR.parent / "eval" / "eval_results.json"))
    args = ap.parse_args()

    registry, honesty = harness.load_registry()
    tools = harness.build_tool_schema(registry)
    dispatcher = harness.Dispatcher(registry, honesty)
    tasks = [json.loads(l) for l in open(HOLDOUT, encoding="utf-8") if l.strip()]
    print(f"[eval] {len(tasks)} holdout tasks x {len(args.models)} models")

    import ollama_util
    ollama_util.free_vram()   # ensure the eval model has VRAM

    results = {}
    for model in args.models:
        print(f"[eval] === {model} ===")
        grades, mets = run_model(model, tasks, tools, dispatcher)
        results[model] = mets
        print(f"[eval] {model}: {mets}")
    Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("[eval] wrote", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
