"""Phase-2/3 (v3): assemble + render the v3 training set.

Sources:
  1. existing PASS + chokepoint-clean teacher traces (batches 1-3) — action-
     downsampled to rebalance (tool-diversity-preserving)
  2. hard negatives (teacher/hard_negatives_v3.jsonl, Phase 1 — all authored,
     grader-validated)
  3. v3 top-up traces (teacher_v3topup_glm) filtered to graded-PASS +
     chokepoint-clean (grading via grade_tier0 --prefix teacher_v3topup_)

The frozen 40-task holdout (eval/golden_holdout.jsonl) is excluded by task_id
AND by exact prompt match (belt and braces). Rendering reuses
format_real.render (Qwen3 no_think multi-turn, assistant-masked layout,
UTF-8 scrub) so the format is byte-compatible with the v2 run.

Target mix ~55% action / 25% clarify / 20% honest_failure: clarify and
honest_failure are kept in full (they're the scarce classes); action is
downsampled to ~55% of the final total, dropping excess traces from the most
over-represented primary tools first (tool diversity preserved).

  python build_train_v3.py            -> data/train_v3.jsonl + a mix report
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "teacher"))

import format_real  # noqa: E402  (render, scrub, GRADED, TRACE_PREFIXES)

TEACHER = HERE / "teacher"
TRACES = HERE.parent / "Jarvis" / "vault" / "traces"
OUT = HERE / "data" / "train_v3.jsonl"
TOPUP_PREFIX = "teacher_v3topup_"
TOPUP_GRADED = TEACHER / "graded_v3topup.jsonl"
HN = TEACHER / "hard_negatives_v3.jsonl"
HOLDOUT = HERE / "eval" / "golden_holdout.jsonl"

ACTION_SHARE = 0.55
SEED = 3407


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip()]


def cat(rec: dict) -> str:
    o = rec["meta"].get("expected_outcome", "success")
    return o if o in ("clarify", "honest_failure") else "action"


def main() -> int:
    holdout = read_jsonl(HOLDOUT)
    holdout_ids = {h["id"] for h in holdout}
    holdout_prompts = {h["prompt"].strip().casefold() for h in holdout}

    # -- source 1: existing PASS+clean batch traces (same filter as format_real)
    passed = format_real.load_graded_pass()
    base = []
    for pfx in format_real.TRACE_PREFIXES:
        for teacher in ("glm", "claude"):
            for r in read_jsonl(TRACES / f"{pfx}{teacher}.jsonl"):
                m = r.get("meta", {})
                if f"{teacher}:{m.get('task_id')}" not in passed:
                    continue
                if m.get("chokepoint") == "fabricated_success":
                    continue
                if m.get("task_id") in holdout_ids:
                    continue
                if (r.get("heard") or "").strip().casefold() in holdout_prompts:
                    continue
                base.append(r)

    # -- source 2: hard negatives (all; authored + grader-validated at build)
    hard = read_jsonl(HN)

    # -- source 3: graded top-up traces
    topup_pass = {g["task_id"] for g in read_jsonl(TOPUP_GRADED)
                  if g["result"] == "PASS"}
    topup = []
    for r in read_jsonl(TRACES / f"{TOPUP_PREFIX}glm.jsonl"):
        m = r.get("meta", {})
        if m.get("task_id") not in topup_pass:
            continue
        if m.get("chokepoint") == "fabricated_success":
            continue
        if (r.get("heard") or "").strip().casefold() in holdout_prompts:
            continue
        topup.append(r)

    pools = {"action": [], "clarify": [], "honest_failure": []}
    for r in base + hard + topup:
        pools[cat(r)].append(r)

    n_c, n_h = len(pools["clarify"]), len(pools["honest_failure"])
    # action count so that action/(action+c+h) ~= ACTION_SHARE
    target_action = int(round((n_c + n_h) * ACTION_SHARE / (1 - ACTION_SHARE)))
    action = pools["action"]
    if len(action) > target_action:
        # drop from the most over-represented primary tool first
        rng = random.Random(SEED)
        by_tool = defaultdict(list)
        for r in action:
            calls = r.get("tool_calls") or []
            by_tool[calls[0]["name"] if calls else "(chat)"].append(r)
        for v in by_tool.values():
            rng.shuffle(v)
        kept = []
        # round-robin across tools, least-represented first each cycle
        while len(kept) < target_action and any(by_tool.values()):
            for tool in sorted(by_tool, key=lambda t: -len(by_tool[t])):
                if by_tool[tool] and len(kept) < target_action:
                    kept.append(by_tool[tool].pop())
        dropped = len(action) - len(kept)
        print(f"[build] action downsampled {len(action)} -> {len(kept)} "
              f"(dropped {dropped}, tool-diversity round-robin)")
        action = kept

    final = action + pools["clarify"] + pools["honest_failure"]
    random.Random(SEED).shuffle(final)

    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        for r in final:
            text = format_real.render(r)
            f.write(json.dumps(
                {"text": text, "task_id": r["meta"]["task_id"],
                 "teacher": r["meta"].get("teacher"),
                 "outcome": r["meta"].get("expected_outcome", "success"),
                 "source": r["meta"].get("source_tier") or "batch"},
                ensure_ascii=False) + "\n")

    n = len(final)
    mix = Counter(cat(r) for r in final)
    srcs = Counter((r["meta"].get("source_tier") or "batch").split("-")[0]
                   for r in final)
    print(f"[build] sources: base={len(base)} hard_neg={len(hard)} "
          f"topup={len(topup)} (topup PASS ids: {len(topup_pass)})")
    print(f"[build] final train_v3.jsonl: {n} examples")
    for k in ("action", "clarify", "honest_failure"):
        print(f"[build]   {k:15s} {mix[k]:4d}  ({100*mix[k]/n:.1f}%)")
    print(f"[build] by source tier: {dict(srcs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
