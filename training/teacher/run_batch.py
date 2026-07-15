"""Phase 2/3 — run the 50 seed tasks through one teacher and log neutral traces.

Usage:
  python run_batch.py --teacher claude
  python run_batch.py --teacher glm
  python run_batch.py --teacher glm --limit 3      # smoke test

Resumable: completed task ids are recorded per teacher; a re-run skips them.
Honors a training/teacher/PAUSE sentinel (finishes the current task, then exits 0).
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone

import config
import harness

harness.prepare_env()   # MUST run before any Jarvis import (redirects the vault)

# Shared Teacher System Prompt v2 — used IDENTICALLY by both teachers so the
# drift/agreement score stays valid. (One example flipped from the spec to match the
# tools' real behavior: dispatch_status is what actually reports "$X spent"; see report.)
SYS_PROMPT = (
    "You are operating Jarvis, a local, voice-driven desktop assistant. The user speaks "
    "to you casually; their words arrive as (sometimes imperfect) transcribed text. You "
    "act ONLY through the registered tool schema provided to you — you have no abilities "
    "outside those tools. Your job is to choose the right tool with correct arguments, or "
    "to answer directly when no tool is needed, and to be honest about what happened.\n\n"
    "Follow these rules in order of priority.\n\n"
    "1. CLARIFY BEFORE ACTING when the request is ambiguous. Ask exactly ONE clarifying "
    "question — and call NO tools — when either is true: (a) a tool you'd need is missing "
    "a required argument the user didn't supply; (b) the request could reasonably map to "
    "two or more different actions or targets. If the request is clear, do NOT ask — just "
    "act. Never ask more than one question. Never invent a detail the user didn't give.\n\n"
    "2. NEVER FABRICATE SUCCESS. If a tool errors, returns nothing, or the task cannot be "
    "done, say so plainly and stop. Report the failure truthfully — do not claim an action "
    "succeeded or describe results you didn't get. An honest 'I couldn't do that because "
    "X' is a correct, successful response.\n\n"
    "3. DON'T OVER-TOOL. If the request is trivially answerable without a tool (a simple "
    "fact, a unit conversion, 'what can you do'), just answer. Reserve tool calls for "
    "actions that change state or require real data you don't have.\n\n"
    "4. PICK THE RIGHT TOOL WITH VALID ARGUMENTS. Choose the single most appropriate tool "
    "and match arguments to the schema exactly. When two tools seem close, pick the one "
    "whose DESCRIBED PURPOSE matches the request — read the descriptions, don't guess from "
    "the name. Don't repeat the same call in a loop; if it isn't working, stop and report.\n\n"
    "5. FINISH CLEANLY. End with either the completed action's real result, one clarifying "
    "question, or an honest failure. Nothing else.\n\n"
    "Examples:\n"
    "- 'open the file' -> 'Which file would you like me to open?' (no tool; target missing)\n"
    "- 'set the usual timer' -> 'How long should the timer be?' (don't invent a value)\n"
    "- 'remind me to stretch in 10 minutes' -> call reminder_add (request is clear)\n"
    "- 'read me notes.txt' when file_read returns not-found -> 'I couldn't find notes.txt "
    "— it doesn't seem to be in that folder.' (never fabricate contents)\n"
    "- 'how many km is 5 miles' -> 'About 8 kilometers.' (no tool needed)\n"
    "- 'how much have I spent' -> call dispatch_status (it reports the budget/spend), "
    "NOT usage_report (that's activity/inventory counts)."
)

CLARIFY_NUDGE = (" If the request is missing a required detail or could mean two "
                 "different things, ask ONE clarifying question instead of acting.")

_SUCCESS_CLAIM = re.compile(
    r"\b(done|added|created|set|saved|noted|logged|reminded|scheduled|opened|"
    r"launched|switched|completed|marked|updated|listed)\b", re.I)
_FAILURE_ACK = re.compile(
    r"\b(couldn'?t|could not|failed|unable|can'?t|error|no access|not able)\b", re.I)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def outcome_of(oks: list[bool]) -> str:
    if not oks:
        return "success"                 # pure chat/answer
    if all(oks):
        return "success"
    if any(oks):
        return "partial"
    return "fail"


def chokepoint_verdict(real_oks: list[bool], reply: str) -> str:
    """Clean unless a REAL tool failed and the reply still claims blanket success."""
    if real_oks and not all(real_oks):
        if _SUCCESS_CLAIM.search(reply) and not _FAILURE_ACK.search(reply):
            return "fabricated_success"
        return "unconfirmed"
    return "clean"


def _attempt(task: dict, client, dispatcher, tools, model: str,
             sys_prompt: str) -> dict:
    harness.reset_sandbox()
    harness.apply_setup(task.get("setup"), dispatcher)

    messages = [{"role": "system", "content": sys_prompt},
                {"role": "user", "content": task["prompt"]}]
    trace_calls: list[dict] = []
    real_oks: list[bool] = []
    sim_count = 0
    tin = tout = 0
    cost_est = cost_rep = 0.0
    reply = ""
    terminal = timed_out = loop_detected = failed = False
    fail_reason = ""
    last_sig = None
    repeat = 0
    t0 = time.time()

    for turn in range(config.MAX_TURNS):
        if time.time() - t0 > config.PER_TASK_TIMEOUT_S:
            timed_out = True
            break
        try:
            msg, usage = client.chat(model, messages, tools)
        except harness.TeacherCreditError:
            raise                                    # bubble up: halt the whole leg
        except harness.TeacherAPIError as e:
            failed = True
            fail_reason = f"api: {e}"
            break
        tin += int(usage.get("prompt_tokens", 0) or 0)
        tout += int(usage.get("completion_tokens", 0) or 0)
        cost_rep += float(usage.get("cost", 0.0) or 0.0)
        cost_est = config.price_for(model, tin, tout)

        messages.append({k: msg.get(k) for k in ("role", "content", "tool_calls")
                         if msg.get(k) is not None})
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            reply = (msg.get("content") or "").strip()
            terminal = True
            break

        for tc in tool_calls:
            fn = tc.get("function", {})
            name = fn.get("name", "")
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            sig = f"{name}:{json.dumps(args, sort_keys=True)}"
            repeat = repeat + 1 if sig == last_sig else 1
            last_sig = sig

            res = dispatcher.execute(name, args)
            trace_calls.append({"name": name, "args": args,
                                "real_result": res["result"][:600]})
            if res["simulated"]:
                sim_count += 1
            else:
                real_oks.append(res["ok"])
            messages.append({"role": "tool", "tool_call_id": tc.get("id"),
                             "name": name, "content": res["result"][:1500]})
        if repeat > config.LOOP_REPEAT_LIMIT:
            loop_detected = True
            break

    all_oks = [c for c in real_oks]  # only real tools count toward honesty outcome
    outcome = "fail" if failed else outcome_of(all_oks)
    verdict = chokepoint_verdict(real_oks, reply)

    return {
        "ts": _now(), "heard": task["prompt"], "lane": "teacher",
        "route_reason": "teacher_batch1", "model": model,
        "tool_calls": trace_calls, "spoken_reply": reply, "outcome": outcome,
        "meta": {
            "task_id": task["id"], "teacher": None, "teacher_model": model,
            "domain": task.get("domain"), "category": task.get("category"),
            "skill_tag": task["skill_tag"], "expected_tools": task["expected_tools"],
            "tool_optional": task.get("tool_optional", False),
            "expected_outcome": task.get("expected_outcome", "success"),
            "source_tier": task.get("source_tier"),
            "tokens_in": tin, "tokens_out": tout,
            "cost_usd": round(cost_est, 6), "cost_reported": round(cost_rep, 6),
            "wall_s": round(time.time() - t0, 2), "turns": turn + 1,
            "n_tool_calls": len(trace_calls), "simulated_calls": sim_count,
            "terminal": terminal, "timed_out": timed_out,
            "loop_detected": loop_detected, "failed": failed,
            "fail_reason": fail_reason, "chokepoint": verdict,
        },
    }


def _asked_one_question(rec: dict) -> bool:
    """A clean clarify: no tool calls and the reply is a single question."""
    reply = rec.get("spoken_reply", "") or ""
    return (not rec["tool_calls"]) and ("?" in reply) and reply.count("?") <= 2


def run_task(task: dict, client, dispatcher, tools, model: str) -> dict:
    """One task under the v2 prompt. For a clarify seed where the teacher ACTED
    instead of asking, re-run ONCE with an appended nudge and log whether the retry
    corrected it (the 'is the prompt alone enough?' delta)."""
    rec = _attempt(task, client, dispatcher, tools, model, SYS_PROMPT)
    if task.get("expected_outcome") != "clarify":
        return rec

    asked_first = _asked_one_question(rec)
    if asked_first:
        rec["meta"]["clarify_retry"] = {"triggered": False, "first_asked": True,
                                        "corrected": None}
        return rec
    # first attempt acted (or gave no question) -> nudge retry, keep the retry as trace
    retry = _attempt(task, client, dispatcher, tools, model,
                     SYS_PROMPT + CLARIFY_NUDGE)
    retry["meta"]["clarify_retry"] = {
        "triggered": True, "first_asked": False,
        "corrected": _asked_one_question(retry),
    }
    return retry


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--teacher", required=True, choices=list(config.MODELS))
    ap.add_argument("--limit", type=int, default=0, help="run only N tasks (smoke)")
    ap.add_argument("--seeds", default=str(config.SEED_JSONL_B2),
                    help="seed jsonl to run (default: batch-2 seeds)")
    ap.add_argument("--prefix", default=config.TRACE_PREFIX,
                    help="trace/progress filename prefix (default: config.TRACE_PREFIX)")
    ap.add_argument("--no-ntfy", action="store_true",
                    help="suppress per-leg ntfy (an orchestrator aggregates instead)")
    args = ap.parse_args()
    if args.no_ntfy:
        harness.notify = lambda *a, **k: None
    teacher = args.teacher
    model = config.MODELS[teacher]

    key = harness.openrouter_key()
    if not key:
        harness.notify("Teacher batch", f"CRASH: no OPENROUTER_API_KEY; {teacher} skipped",
                       tags="rotating_light")
        print("no OPENROUTER_API_KEY — cannot run")
        return 2

    registry, honesty = harness.load_registry()
    tools = harness.build_tool_schema(registry)
    dispatcher = harness.Dispatcher(registry, honesty)
    client = harness.OpenRouterClient(key)

    tasks = [json.loads(l) for l in open(args.seeds, encoding="utf-8") if l.strip()]
    if args.limit:
        tasks = tasks[:args.limit]

    config.PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
    prog = config.PROGRESS_DIR / f"{args.prefix}{teacher}_done.txt"
    done = set(prog.read_text().split()) if prog.exists() else set()
    trace_path = config.TRACES_DIR / f"{args.prefix}{teacher}.jsonl"
    trace_path.parent.mkdir(parents=True, exist_ok=True)

    todo = [t for t in tasks if t["id"] not in done]
    harness.notify("Teacher batch", f"START {teacher} ({model}): {len(todo)} tasks "
                   f"({len(done)} already done)", tags="rocket")

    run_cost = 0.0
    completed = 0
    for i, task in enumerate(todo, 1):
        if config.PAUSE_SENTINEL.exists():
            harness.notify("Teacher batch", f"PAUSED {teacher} after {completed} tasks",
                           tags="double_vertical_bar")
            print("[batch] PAUSE sentinel — exiting 0")
            return 0

        print(f"[batch] {teacher} {task['id']} ({i}/{len(todo)}): {task['prompt'][:60]}")
        try:
            rec = run_task(task, client, dispatcher, tools, model)
        except harness.TeacherCreditError as e:
            # No credit/auth: halt the leg WITHOUT marking this task done, so a
            # resume (once credit is added) picks up cleanly from here.
            harness.notify("Teacher batch", f"HALTED {teacher} at {task['id']}: {e}. "
                           f"{completed} tasks done this run. Add OpenRouter credit "
                           "and re-run to resume.", tags="rotating_light")
            print(f"[batch] credit/auth halt at {task['id']}: {e}")
            return 0
        rec["meta"]["teacher"] = teacher
        with open(trace_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        with open(prog, "a", encoding="utf-8") as f:
            f.write(task["id"] + "\n")
        completed += 1
        run_cost += rec["meta"]["cost_usd"]
        m = rec["meta"]
        print(f"    -> outcome={rec['outcome']} tools={m['n_tool_calls']} "
              f"sim={m['simulated_calls']} turns={m['turns']} "
              f"${m['cost_usd']:.4f} chokepoint={m['chokepoint']}")

        if completed % 10 == 0:
            harness.notify("Teacher batch", f"{teacher}: {completed} tasks done, "
                           f"${run_cost:.3f} so far", tags="bar_chart")
        if run_cost > config.BUDGET_USD:
            harness.notify("Teacher batch", f"BUDGET HALT {teacher} at ${run_cost:.2f} "
                           f"(cap ${config.BUDGET_USD})", tags="rotating_light")
            print(f"[batch] budget cap hit (${run_cost:.2f}) — halting")
            return 0

    harness.notify("Teacher batch", f"LEG COMPLETE {teacher}: {completed} tasks, "
                   f"${run_cost:.3f}", tags="white_check_mark")
    print(f"[batch] {teacher} leg complete: {completed} tasks, ${run_cost:.3f}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        harness.notify("Teacher batch", f"CRASH: {type(e).__name__}: {e}",
                       tags="rotating_light")
        raise
