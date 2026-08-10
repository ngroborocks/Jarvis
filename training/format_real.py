"""Phase 3 — format ALL graded, chokepoint-clean teacher traces into the Qwen3
no_think MULTI-TURN training format, and carve out a frozen eval holdout.

Multi-turn: system -> user -> [assistant(<tool_call>) -> tool(<tool_response>)]* ->
assistant(final). Each assistant turn carries the empty no_think block
(`<think>\n\n</think>`). Loss masking is assistant-tokens-only (the training script wires
Unsloth train_on_responses_only with the RESPONSE_PART marker below). Tool-result turns
are context (masked). Free text is UTF-8-scrubbed; [SANDBOX-SIM] markers are stripped so
the context reads naturally. Tool-call JSON is never altered.

Outputs:
  training/data/train_real.jsonl      (rendered "text" + light meta; holdout excluded)
  training/eval/golden_holdout.jsonl  (~40 task specs, stratified; NEVER trained on)
"""
from __future__ import annotations

import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEACHER = HERE / "teacher"
TRACES = HERE.parent / "Jarvis" / "vault" / "traces"

INSTRUCTION_PART = "<|im_start|>user\n"
RESPONSE_PART = "<|im_start|>assistant\n"

PERSONA = (
    "You are Jarvis, a concise, dry, helpful voice assistant on the user's Windows PC. "
    "You address the user as \"sir\". You act through your tools: call the right tool for "
    "an action, ask ONE question if a request is ambiguous, answer directly when no tool "
    "is needed, and never claim an action you didn't really perform.")

TRACE_PREFIXES = ["teacher_batch1_", "teacher_batch2_", "teacher_batch3_"]
GRADED = {"batch1": TEACHER / "graded_batch1_v2.jsonl",
          "batch2": TEACHER / "graded_batch2.jsonl",
          "batch3": TEACHER / "graded_batch3.jsonl"}
SEEDS = ["teacher/seed_tasks.jsonl", "teacher/seed_tasks_batch2.jsonl",
         "teacher/seed_tasks_batch3.jsonl"]

_MOJI = re.compile(r"â€|Ã.|Â.")


def scrub(t: str) -> str:
    t = re.sub(r"\[SANDBOX-SIM\]\s*", "", t or "")
    if _MOJI.search(t):
        try:
            f = t.encode("cp1252", "strict").decode("utf-8", "strict")
            if "�" not in f:
                t = f
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return t


def _assistant(content: str) -> str:
    return f"<|im_start|>assistant\n<think>\n\n</think>\n\n{content}<|im_end|>\n"


def render(trace: dict) -> str:
    out = (f"<|im_start|>system\n{PERSONA}<|im_end|>\n"
           f"<|im_start|>user\n{scrub(trace['heard'])}<|im_end|>\n")
    for c in trace.get("tool_calls", []):
        payload = json.dumps({"name": c["name"], "arguments": c.get("args", {})},
                             ensure_ascii=False)
        out += _assistant(f"<tool_call>\n{payload}\n</tool_call>")
        out += (f"<|im_start|>user\n<tool_response>\n{scrub(str(c.get('real_result','')))}"
                f"\n</tool_response><|im_end|>\n")
    reply = scrub(trace.get("spoken_reply", "") or "")
    if reply:
        out += _assistant(reply)
    return out


def load_graded_pass() -> set:
    """Set of 'teacher:task_id' that PASSED grading."""
    ok = set()
    for f in GRADED.values():
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    g = json.loads(line)
                    if g["result"] == "PASS":
                        ok.add(g["id"])
    return ok


def load_seeds() -> dict:
    out = {}
    for rel in SEEDS:
        p = HERE / rel
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    s = json.loads(line)
                    out[s["id"]] = s
    return out


def main() -> int:
    (HERE / "data").mkdir(exist_ok=True)
    (HERE / "eval").mkdir(exist_ok=True)
    passed = load_graded_pass()
    seeds = load_seeds()

    # gather all PASS + chokepoint-clean traces
    traces = []
    for pfx in TRACE_PREFIXES:
        for teacher in ("glm", "claude"):
            f = TRACES / f"{pfx}{teacher}.jsonl"
            if not f.exists():
                continue
            for line in f.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                r = json.loads(line)
                m = r.get("meta", {})
                tid = m.get("task_id")
                if f"{teacher}:{tid}" not in passed:
                    continue
                if m.get("chokepoint") == "fabricated_success":
                    continue
                traces.append(r)

    # stratified holdout of ~40 by (source_tier bucket, expected_outcome)
    rng = random.Random(1234)
    buckets = defaultdict(list)
    for r in traces:
        m = r["meta"]
        tier = (m.get("source_tier") or "batch1").split("-")[0]
        buckets[(tier, m.get("expected_outcome", "success"))].append(r)
    holdout_ids = set()
    # guarantee clarify + honest_failure coverage, then spread across tiers
    for key in sorted(buckets, key=lambda k: (k[1] != "clarify", k[1] != "honest_failure")):
        pool = [r for r in buckets[key] if r["meta"]["task_id"] not in holdout_ids]
        rng.shuffle(pool)
        take = 6 if key[1] in ("clarify", "honest_failure") else 3
        for r in pool[:take]:
            holdout_ids.add(r["meta"]["task_id"])
        if len(holdout_ids) >= 40:
            break
    holdout_ids = set(list(holdout_ids)[:40])

    # write train (exclude holdout task_ids entirely)
    train_path = HERE / "data" / "train_real.jsonl"
    n_train = 0
    with open(train_path, "w", encoding="utf-8") as f:
        for r in traces:
            if r["meta"]["task_id"] in holdout_ids:
                continue
            text = render(r)
            f.write(json.dumps({"text": text, "task_id": r["meta"]["task_id"],
                                "teacher": r["meta"]["teacher"],
                                "outcome": r["meta"].get("expected_outcome", "success")},
                               ensure_ascii=False) + "\n")
            n_train += 1

    # write eval holdout task specs (prefer the seed spec; fall back to trace meta)
    eval_path = HERE / "eval" / "golden_holdout.jsonl"
    ho = []
    for tid in holdout_ids:
        r = next(r for r in traces if r["meta"]["task_id"] == tid)
        m = r["meta"]
        s = dict(seeds.get(tid) or {})          # seed spec (has setup) if present
        s.setdefault("id", tid)
        s.setdefault("prompt", r["heard"])
        s.setdefault("skill_tag", m.get("skill_tag"))
        s.setdefault("setup", None)
        # always trust the trace meta for the grading-relevant fields (batch1 seeds lack them)
        s["expected_tools"] = m.get("expected_tools", s.get("expected_tools", []))
        s["tool_optional"] = m.get("tool_optional", s.get("tool_optional", False))
        s["expected_outcome"] = m.get("expected_outcome", "success")
        s["source_tier"] = m.get("source_tier") or s.get("source_tier") or "batch1"
        ho.append(s)
    with open(eval_path, "w", encoding="utf-8") as f:
        for s in ho:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

    print(f"[format_real] PASS+clean traces: {len(traces)}")
    print(f"[format_real] train_real.jsonl: {n_train}  (holdout tasks excluded)")
    print(f"[format_real] golden_holdout.jsonl: {len(ho)} tasks")
    print(f"[format_real] holdout outcomes: "
          f"{dict(Counter(s['expected_outcome'] for s in ho))}")
    print(f"[format_real] holdout tiers: "
          f"{dict(Counter((s.get('source_tier') or 'batch1').split('-')[0] for s in ho))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
