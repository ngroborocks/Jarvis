"""Phase-0 preflight for dataset v4: registry loads, exclusion set built,
current graded-pool balance printed.

  python preflight_v4.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import config  # noqa: E402
import harness  # noqa: E402

harness.prepare_env()

V3_FAILURE_IDS = ["b2-0134", "b3-0154", "b2-0142", "b3-0145", "b3-0150", "b3-0009"]


def main() -> int:
    registry, honesty = harness.load_registry()
    tools = harness.build_tool_schema(registry)
    assert len(tools) == 47, f"expected 47 tools, got {len(tools)}"
    print(f"[preflight] tool registry: {len(tools)} model-callable tools OK")

    holdout = [json.loads(l) for l in
               (HERE.parent / "eval" / "golden_holdout.jsonl")
               .read_text(encoding="utf-8").splitlines() if l.strip()]
    ids = {h["id"] for h in holdout}
    prompts = {h["prompt"].strip().casefold() for h in holdout}
    missing = [i for i in V3_FAILURE_IDS if i not in ids]
    print(f"[preflight] exclusion set: {len(ids)} holdout ids, "
          f"{len(prompts)} prompts; v3 failure ids all in holdout: {not missing}"
          + (f" (MISSING: {missing})" if missing else ""))

    graded: Counter = Counter()
    for name in ["graded_batch1_v2.jsonl", "graded_batch2.jsonl",
                 "graded_batch3.jsonl", "graded_v3topup.jsonl"]:
        f = HERE / name
        if not f.exists():
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                g = json.loads(line)
                if g["result"] == "PASS":
                    graded[g.get("expected_outcome", "success")] += 1
    n = sum(graded.values())
    print(f"[preflight] graded-PASS pool: n={n} — " +
          " · ".join(f"{k} {v} ({100*v/n:.0f}%)" for k, v in graded.most_common()))
    print(f"[preflight] bake-off teachers: "
          f"{ {k: v for k, v in config.MODELS.items() if k != 'claude'} }")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
