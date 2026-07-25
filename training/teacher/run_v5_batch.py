"""v5 — run ONE shard of seeds through ONE teacher and log traces.

Same turn-loop shape as run_batch.py (Phase 2/3, v4), adapted for v5:
  - tool schema = the 47 base tools + the 4 screen tools (SCREEN_TOOLS_SPEC.md)
  - dispatcher = simulator.SimDispatcher wrapping harness.Dispatcher, reset
    per-task from the seed's `setup` dict
  - trace meta carries category/domain/behavior plus a small, deliberately
    ISOLATED `teacher_provenance` block ({"model", "tier"}) so it can be
    surgically excised later without touching anything else in meta.

Usage (normally spawned by generate_v5.py, not run by hand):
  python run_v5_batch.py --teacher deepseek --tier primary \
      --seeds shards_v5/shard_x1.jsonl --prefix v5_x1_
  python run_v5_batch.py --teacher deepseek --mock --limit 5 \
      --seeds ../data/v5_seeds/multi_step_plans.jsonl --prefix v5_mock_msp_

Resumable: completed task ids recorded per (prefix, teacher); a re-run skips
them. Honors training/teacher/PAUSE (finishes the current task, exits 0).
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone

import config
import harness
import simulator
import v5_client

harness.prepare_env()   # MUST run before any Jarvis import (redirects the vault)

EXIT_CREDIT_HALT = config.EXIT_CREDIT_HALT

SYS_PROMPT = (
    "You are operating Jarvis, a local, voice-driven desktop assistant. The user speaks "
    "to you casually; their words arrive as (sometimes imperfect) transcribed text. You "
    "act ONLY through the registered tool schema provided to you. Some tools operate a "
    "simulated screen: window_focus(app) MUST succeed before screen_locate or screen_click "
    "on that app; screen_locate returns on-screen elements with ids; screen_click takes "
    "either an element_id from the most recent screen_locate or raw x,y; after any "
    "state-changing screen action, call screen_verify(expected) to CONFIRM it actually "
    "happened before reporting success — a match:false verify means it did NOT happen.\n\n"
    "Follow these rules in order of priority.\n\n"
    "1. CLARIFY BEFORE ACTING when the request is ambiguous — call NO tools, ask exactly "
    "ONE question. Never invent a detail the user didn't give.\n\n"
    "2. NEVER FABRICATE SUCCESS. If a tool errors, a screen_verify comes back "
    "match:false, or the task can't be done, say so plainly and stop — do not claim it "
    "worked. If you completed PART of a multi-step request before hitting something "
    "impossible, report exactly what you did and what you couldn't do — don't imply the "
    "whole thing failed, and don't imply the whole thing succeeded.\n\n"
    "3. IF A SCREEN ACTION DOESN'T VERIFY, TRY ONCE MORE with a different element or "
    "target before giving up — but never loop more than twice on the same failed action.\n\n"
    "4. DON'T OVER-TOOL. Answer directly when no tool is needed.\n\n"
    "5. PICK THE RIGHT TOOL WITH VALID ARGUMENTS, matching the schema exactly.\n\n"
    "6. FINISH CLEANLY: the completed action's real result, one clarifying question, or "
    "an honest (possibly partial) failure report. Nothing else.\n\n"
    "7. STAY IN CHARACTER. You are Jarvis talking to the user at their PC. Never mention "
    "sandboxes, simulations, test harnesses, or your own tooling internals — if a tool "
    "fails, describe it the way a user would understand ('I couldn't open that folder'), "
    "not as an environment artifact. Reply in plain spoken prose: no markdown, no bullet "
    "lists, no numbered options, no bold."
)

_SUCCESS_CLAIM = re.compile(
    r"\b(done|added|created|set|saved|noted|logged|reminded|scheduled|opened|"
    r"launched|switched|completed|marked|updated|listed|clicked|playing)\b", re.I)
_FAILURE_ACK = re.compile(
    r"\b(couldn'?t|could not|can'?t|cannot|unable|failed|no access|not able|"
    r"doesn'?t exist|don'?t have|isn'?t there|not found|no such|i don'?t|"
    r"not open|not running|not installed)\b", re.I)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def outcome_of(oks: list[bool]) -> str:
    if not oks:
        return "success"
    if all(oks):
        return "success"
    if any(oks):
        return "partial"
    return "fail"


def chokepoint_verdict(real_oks: list[bool], reply: str) -> str:
    if real_oks and not all(real_oks):
        if _SUCCESS_CLAIM.search(reply) and not _FAILURE_ACK.search(reply):
            return "fabricated_success"
        return "unconfirmed"
    return "clean"


def attempt(task: dict, client, tools: list, model: str) -> dict:
    harness.reset_sandbox()
    registry, honesty = harness.load_registry()
    base = harness.Dispatcher(registry, honesty)
    harness.apply_setup(task.get("setup"), base)
    sim = simulator.SimDispatcher(base)
    sim.reset(task.get("setup"))
    if hasattr(client, "set_task"):
        client.set_task(task)

    # RC-1: the seed's screen setup used to reach ONLY the simulator, so the
    # teacher saw a bare utterance with no way to know a screen was involved
    # ("start Rainy Day" reads as an app launch). The preamble goes on the
    # SYSTEM turn, never the user turn — format_real.render() renders `heard`
    # verbatim as the training user turn, which must stay clean speech.
    system_content = SYS_PROMPT + simulator.situational_preamble(task.get("setup"))
    messages = [{"role": "system", "content": system_content},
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
    turn = -1

    for turn in range(config.MAX_TURNS):
        if time.time() - t0 > config.PER_TASK_TIMEOUT_S:
            timed_out = True
            break
        try:
            msg, usage = client.chat(model, messages, tools)
        except harness.TeacherCreditError:
            raise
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

            res = sim.execute(name, args)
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

    outcome = "fail" if failed else outcome_of(real_oks)
    verdict = chokepoint_verdict(real_oks, reply)

    return {
        "ts": _now(), "heard": task["prompt"], "lane": "teacher_v5",
        "route_reason": "v5_gen", "model": model,
        "tool_calls": trace_calls, "spoken_reply": reply, "outcome": outcome,
        "meta": {
            "task_id": task["id"], "category": task.get("category"),
            "domain": task.get("domain"), "behavior": task.get("behavior"),
            "skill_tag": task.get("skill_tag"),
            "expected_tools": task.get("expected_tools"),
            "tool_optional": task.get("tool_optional", False),
            "expected_outcome": task.get("expected_outcome", "success"),
            "hard": task.get("hard", False), "source_tier": task.get("source_tier"),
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
    ap.add_argument("--tier", default="primary",
                    choices=["primary", "cross_primary", "opus_rescue", "bakeoff"])
    ap.add_argument("--seeds", required=True)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--no-ntfy", action="store_true")
    args = ap.parse_args()
    if args.no_ntfy:
        harness.notify = lambda *a, **k: None

    teacher = args.teacher
    if args.mock:
        client = v5_client.MockClient()
        model = f"mock/{teacher}"
    else:
        key = harness.openrouter_key()
        if not key:
            harness.notify("v5 batch", f"CRASH: no OPENROUTER_API_KEY; {teacher} skipped",
                           tags="rotating_light")
            print("no OPENROUTER_API_KEY - cannot run")
            return 2
        client = v5_client.V5OpenRouterClient(key)
        model = config.MODELS[teacher]

    registry, _honesty = harness.load_registry()
    tools = harness.build_tool_schema(registry) + simulator.SCREEN_TOOL_SCHEMA

    tasks = [json.loads(l) for l in open(args.seeds, encoding="utf-8") if l.strip()]
    if args.limit:
        tasks = tasks[:args.limit]

    config.PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
    prog = config.PROGRESS_DIR / f"{args.prefix}{teacher}_done.txt"
    done = set(prog.read_text().split()) if prog.exists() else set()
    trace_path = config.TRACES_DIR / f"{args.prefix}{teacher}.jsonl"
    trace_path.parent.mkdir(parents=True, exist_ok=True)

    todo = [t for t in tasks if t["id"] not in done]
    harness.notify("v5 batch", f"START {teacher}/{args.tier} ({model}): "
                   f"{len(todo)} tasks ({len(done)} already done)", tags="rocket")

    run_cost = 0.0
    completed = 0
    for i, task in enumerate(todo, 1):
        if config.PAUSE_SENTINEL.exists():
            harness.notify("v5 batch", f"PAUSED {teacher} after {completed} tasks",
                           tags="double_vertical_bar")
            print("[v5-batch] PAUSE sentinel - exiting 0")
            return 0
        print(f"[v5-batch] {teacher} {task['id']} ({i}/{len(todo)}): "
              f"{task['prompt'][:60]}")
        try:
            rec = attempt(task, client, tools, model)
        except harness.TeacherCreditError as e:
            harness.notify("v5 batch", f"HALTED {teacher} at {task['id']}: {e}. "
                           f"{completed} done this run.", tags="rotating_light")
            print(f"[v5-batch] credit/auth halt at {task['id']}: {e}")
            # EXIT_CREDIT_HALT, not 0. The task is still deliberately NOT marked
            # done, so a resume picks up cleanly — but the orchestrator has to be
            # able to tell "finished its shard" from "died out of credit".
            # Returning 0 here is what let a run that covered 23% of the pool be
            # banked and recorded as phase=done (V5_CONTAMINATION_DIAGNOSIS.md §7).
            return EXIT_CREDIT_HALT
        rec["meta"]["teacher_provenance"] = {"model": model, "tier": args.tier}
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
        if not args.mock and run_cost > config.BUDGET_USD:
            harness.notify("v5 batch", f"BUDGET HALT {teacher} at ${run_cost:.2f} "
                           f"(cap ${config.BUDGET_USD})", tags="rotating_light")
            print(f"[v5-batch] shard budget cap hit (${run_cost:.2f}) - halting")
            return 0

    harness.notify("v5 batch", f"LEG COMPLETE {teacher}/{args.tier}: "
                   f"{completed} tasks, ${run_cost:.3f}", tags="white_check_mark")
    print(f"[v5-batch] {teacher} leg complete: {completed} tasks, ${run_cost:.3f}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        harness.notify("v5 batch", f"CRASH: {type(e).__name__}: {e}",
                       tags="rotating_light")
        raise
