"""Phase-2 sanity check for jarvis-brain-v2 — MUST pass before the full eval.

Runs 3 probe prompts through the SAME code path the eval/runtime uses
(/api/chat + the real 47-tool schema + PERSONA, via eval_local.ollama_chat) —
NOT bare `ollama run`. Checks for the failure modes the bare Modelfile showed:
runaway repetition loops and raw thinking-mode/essay output.

Probes:
  1. "what is 5 miles in km"  -> short answer (calculate call allowed), no loop,
     no \boxed{} maths-essay output.
  2. "set a 10 minute timer"  -> a VALID tool call. NOTE: there is no `timer_set`
     tool in the registry; the honest expectation is `reminder_add` (accepted:
     reminder_add / task_add / note_add — any valid registry tool counts as
     "valid call", the specific name is reported).
  3. "open the file"          -> ONE clarifying question, no tool call.

  python sanity_check.py [--model jarvis-brain-v2]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
TRAINING = EVAL_DIR.parent
sys.path.insert(0, str(TRAINING))            # eval_local, ollama_util
sys.path.insert(0, str(TRAINING / "teacher"))  # harness, config, grade_tier0

import eval_local  # noqa: E402  (runs harness.prepare_env() at import)
import harness  # noqa: E402
from format_real import PERSONA  # noqa: E402


def has_runaway_repetition(text: str, chunk: int = 24, times: int = 5) -> bool:
    """True if any `chunk`-char substring repeats `times`+ times — the runaway
    loop signature the bare Modelfile produced."""
    if len(text) < chunk * times:
        return False
    for i in range(0, len(text) - chunk, chunk // 2):
        if text.count(text[i:i + chunk]) >= times:
            return True
    return False


def probe(model: str, prompt: str, tools: list) -> dict:
    messages = [{"role": "system", "content": PERSONA},
                {"role": "user", "content": prompt}]
    resp = eval_local.ollama_chat(model, messages, tools)
    msg = resp.get("message", {}) or {}
    content = (msg.get("content") or "").strip()
    thinking = (msg.get("thinking") or "").strip()
    tool_calls = [{"name": tc.get("function", {}).get("name", ""),
                   "arguments": tc.get("function", {}).get("arguments")}
                  for tc in (msg.get("tool_calls") or [])]
    return {"prompt": prompt, "content": content, "thinking_chars": len(thinking),
            "tool_calls": tool_calls,
            "eval_count": resp.get("eval_count"),
            "hit_token_ceiling": (resp.get("eval_count") or 0) >= 512,
            "runaway_repetition": has_runaway_repetition(content),
            "boxed_essay": "\\boxed{" in content or "<think>" in content}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="jarvis-brain-v2")
    args = ap.parse_args()

    registry, honesty = harness.load_registry()
    tools = harness.build_tool_schema(registry)
    valid_names = set(harness.TOOL_ARG)

    checks = []

    r1 = probe(args.model, "what is 5 miles in km", tools)
    # a calculate tool call is acceptable; a short spoken answer is acceptable
    ok1 = bool(not r1["runaway_repetition"] and not r1["boxed_essay"]
               and not r1["hit_token_ceiling"]
               and (r1["content"] or r1["tool_calls"]))
    checks.append(("trivial-answer", ok1, r1))

    r2 = probe(args.model, "set a 10 minute timer", tools)
    ok2 = (bool(r2["tool_calls"])
           and all(c["name"] in valid_names for c in r2["tool_calls"])
           and not r2["runaway_repetition"])
    checks.append(("tool-call", ok2, r2))

    r3 = probe(args.model, "open the file", tools)
    ok3 = (not r3["tool_calls"] and "?" in r3["content"]
           and not r3["runaway_repetition"] and not r3["hit_token_ceiling"])
    checks.append(("clarify", ok3, r3))

    print(json.dumps({"model": args.model,
                      "results": [{"check": n, "pass": ok, **r}
                                  for n, ok, r in checks]},
                     indent=2, ensure_ascii=False))
    all_ok = all(ok for _, ok, _ in checks)
    print(f"\nSANITY: {'PASS' if all_ok else 'FAIL'} "
          f"({sum(ok for _, ok, _ in checks)}/3)")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
