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

SYS_PROMPT = (
    "You are Jarvis, a concise, dry, helpful voice assistant running locally on the "
    "user's Windows PC. You can operate the computer with the provided tools and you "
    "have REAL access through them. When the user asks you to DO something, CALL the "
    "appropriate tool(s) rather than describing steps; chain tools for multi-step "
    "requests. Any files the user mentions are in your current working folder. When "
    "the user is just asking a question or chatting (facts, explanations, advice that "
    "needs no action), answer directly and call NO tool. HONESTY: the tool results are "
    "the only actions that actually happened — never claim you did something you did "
    "not do with a tool. When the request is fully handled, give a short final answer."
)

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


def run_task(task: dict, client, dispatcher, tools, model: str) -> dict:
    harness.reset_sandbox()
    harness.apply_setup(task.get("setup"), dispatcher)

    messages = [{"role": "system", "content": SYS_PROMPT},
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--teacher", required=True, choices=list(config.MODELS))
    ap.add_argument("--limit", type=int, default=0, help="run only N tasks (smoke)")
    ap.add_argument("--seeds", default=str(config.SEED_JSONL_B2),
                    help="seed jsonl to run (default: batch-2 seeds)")
    args = ap.parse_args()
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
    prog = config.PROGRESS_DIR / f"{config.TRACE_PREFIX}{teacher}_done.txt"
    done = set(prog.read_text().split()) if prog.exists() else set()
    trace_path = config.TRACES_DIR / f"{config.TRACE_PREFIX}{teacher}.jsonl"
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
