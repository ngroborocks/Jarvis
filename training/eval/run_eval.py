"""Phase-3 eval: stock qwen3:30b-a3b vs jarvis-brain-v2 (full MoE merge) on the
frozen 40-task holdout, with per-task raw results.

Thin wrapper over training/eval_local.py (the Phase-7 auto-train runner) so the
settings are IDENTICAL to the previous baseline run: same /api/chat options
(temperature 0.3, num_predict 512, num_ctx 8192), same 47-tool schema, same
sandbox dispatcher + honesty chokepoint, same grader (grade_tier0.grade_v2).
The only addition: raw per-task records are saved to results_stock.jsonl /
results_v2.jsonl, and aggregates go to eval_results_fullmerge.json (the old
eval_results.json — the attention-only-merge run — is preserved untouched).

  python run_eval.py
  python run_eval.py --models qwen3:30b-a3b:results_stock_r2.jsonl \
                              jarvis-brain-v2:results_v2_r2.jsonl \
                              jarvis-brain-v3:results_v3.jsonl \
                     --out eval_results_v3run.json

Candidate rows for the promotion-gate bake-off (add as model:results pairs):
  qwen3:30b-a3b (stock baseline) . jarvis-brain-v2 . jarvis-brain-v4-30b .
  jarvis-brain-v4-8b-domain{A,B,C} . jarvis-brain-v5-30b .
  qwen3:1.7b:results_micro_1p7b.jsonl   # EXPERIMENTAL micro tier, registered
                                         # 2026-09-07 (model_config.MICRO_TIER);
                                         # eval-only, never the live brain.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
TRAINING = EVAL_DIR.parent
sys.path.insert(0, str(TRAINING))              # eval_local, ollama_util
sys.path.insert(0, str(TRAINING / "teacher"))  # harness, config, grade_tier0

import eval_local  # noqa: E402  (runs harness.prepare_env() at import)
import grade_tier0  # noqa: E402
import harness  # noqa: E402

MODELS = [("qwen3:30b-a3b", "results_stock.jsonl"),
          ("jarvis-brain-v2", "results_v2.jsonl")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=None,
                    help="model:results_file.jsonl pairs (default: the v2-run pair)")
    ap.add_argument("--out", default="eval_results_fullmerge.json",
                    help="aggregate metrics filename (under training/eval/)")
    ap.add_argument("--tool-rag", action="store_true",
                    help="offer each task only the tools tools/tool_rag.py retrieves "
                         "for its prompt (+ the core set) instead of all 47")
    ap.add_argument("--k", type=int, default=None,
                    help="top-k for --tool-rag (default: tool_rag.k_default())")
    args = ap.parse_args()
    global MODELS
    if args.models:
        MODELS = [tuple(m.rsplit(":", 1)) for m in args.models]
    registry, honesty = harness.load_registry()
    tools = harness.build_tool_schema(registry)
    rag = None
    if args.tool_rag:
        from tools import tool_rag
        rag = tool_rag
        idx = tool_rag.get_index()
        if idx is None:
            raise SystemExit("[eval] --tool-rag: no embedding available (Ollama nomic-embed-text down?)")
        print(f"[eval] tool-rag ON: k={args.k or tool_rag.k_default()} core={tool_rag.core()} "
              f"index={len(idx.names)} tools via {idx.source}", flush=True)
    dispatcher = harness.Dispatcher(registry, honesty)
    tasks = [json.loads(l) for l in open(eval_local.HOLDOUT, encoding="utf-8")
             if l.strip()]
    print(f"[eval] {len(tasks)} holdout tasks x {len(MODELS)} models", flush=True)

    import ollama_util
    results = {}
    for model, outname in MODELS:
        ollama_util.free_vram()  # swap models cleanly; never touches disk store
        print(f"[eval] === {model} ===", flush=True)
        recs, grades = [], []
        for i, t in enumerate(tasks, 1):
            task_tools = tools
            rag_meta = None
            if rag is not None:
                task_tools = rag.filter_schemas(t["prompt"], tools, args.k, force=True)
                offered = [s["function"]["name"] for s in task_tools]
                exp = t.get("expected_tools") or []
                hit = [(e in offered) or bool(grade_tier0.ALT.get(e, set()) & set(offered))
                       for e in exp]
                rag_meta = {"k": args.k or rag.k_default(), "n_offered": len(offered),
                            "offered": offered,
                            "expected_all_offered": all(hit) if exp else None,
                            "expected_any_offered": any(hit) if exp else None}
            rec = eval_local.eval_task(t, model, task_tools, dispatcher)
            if rag_meta is not None:
                rec["meta"]["rag"] = rag_meta
            passed, reasons = grade_tier0.grade_v2(rec)
            rec["meta"]["grade"] = "PASS" if passed else "FAIL"
            rec["meta"]["grade_reasons"] = reasons
            recs.append(rec)
            grades.append({"task_id": t["id"],
                           "result": "PASS" if passed else "FAIL",
                           "reasons": reasons})
            print(f"  [{model}] {i}/{len(tasks)} {t['id']} "
                  f"{t['expected_outcome']}: {'PASS' if passed else 'FAIL'}"
                  f"{(' — ' + '; '.join(reasons)) if reasons and not passed else ''}",
                  flush=True)
        with open(EVAL_DIR / outname, "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        mets = eval_local.metrics(recs, grades)
        results[model] = mets
        print(f"[eval] {model}: {mets}", flush=True)

    out = EVAL_DIR / args.out          # was hardcoded; --out was parsed and ignored (V6_PLAN debt)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"[eval] wrote {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
