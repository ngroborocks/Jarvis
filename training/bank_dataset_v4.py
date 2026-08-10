"""Phase-3 (v4): bank the versioned training dataset. RUN AFTER generation:

  1. run_batch.py --teacher deepseek --seeds seeds_v4_action.jsonl  --prefix teacher_v4gen_
     run_batch.py --teacher deepseek --seeds seeds_v4_failure.jsonl --prefix teacher_v4gen_
     run_batch.py --teacher minimax  --seeds seeds_v4_clarify.jsonl --prefix teacher_v4gen_
  2. grade_tier0.py --version v2 --prefix teacher_v4gen_ --out graded_v4gen.jsonl
  3. python bank_dataset_v4.py        (this script; use training/.venv for the
                                       tokenizer sanity step, or pass --no-tokenize)

Assembles train_v4.jsonl from:
  - v4 generation passes (chokepoint-clean, graded PASS)
  - bake-off passes (graded_bakeoff.jsonl — measurement set, still good data)
  - v3 hard-negative SIBLINGS (the 6 exact holdout prompts are excluded by the
    holdout prompt guard below — belt and braces vs hardcoding ids)
  - prior batch + v3 top-up passes (still-relevant prior data)

Dedupe: exact prompt (casefold), newest source wins (v4 > bakeoff > hn3 > prior).
Contamination guard: holdout excluded by task_id AND exact prompt AND
Jaccard>=0.7 near-dup; drop counts recorded in the manifest.
Mix: action downsampled (tool-diversity round-robin) to ~40% of the final set
(target ~40/30/30). Renders via format_real.render (Qwen3 no_think multi-turn,
assistant-mask markers, UTF-8 scrub). DATA PREP ONLY — never launches training.

Outputs: data/train_v4.jsonl, data/train_v4.manifest.json,
backup copy + manifest at C:\\Users\\NEILG\\Desktop\\jarvis_dataset_bank\\.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "teacher"))

import format_real  # noqa: E402

TEACHER = HERE / "teacher"
TRACES = HERE.parent / "Jarvis" / "vault" / "traces"
OUT = HERE / "data" / "train_v4.jsonl"
MANIFEST = HERE / "data" / "train_v4.manifest.json"
BACKUP_DIR = Path(r"C:\Users\NEILG\Desktop\jarvis_dataset_bank")
HOLDOUT = HERE / "eval" / "golden_holdout.jsonl"
ACTION_SHARE = 0.40
SEED = 20260715
_WORD = re.compile(r"[a-z0-9']+")


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip()]


def norm(s: str) -> set[str]:
    return set(_WORD.findall(s.casefold()))


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def cat(rec: dict) -> str:
    o = rec["meta"].get("expected_outcome", "success")
    return o if o in ("clarify", "honest_failure") else "action"


def gather() -> tuple[list[tuple[int, dict]], dict]:
    """(priority, trace) pairs; higher priority wins dedupe."""
    src_stats: Counter = Counter()
    out: list[tuple[int, dict]] = []

    def add(recs, passed_key, prio, label):
        for r in recs:
            m = r.get("meta", {})
            if m.get("chokepoint") == "fabricated_success":
                src_stats[f"{label}:chokepoint_excluded"] += 1
                continue
            if passed_key and passed_key(r) is False:
                continue
            out.append((prio, r))
            src_stats[label] += 1

    # v4 generation (prio 4)
    g4 = {(g["teacher"], g["task_id"]) for g in read_jsonl(TEACHER / "graded_v4gen.jsonl")
          if g["result"] == "PASS"}
    for t in ("deepseek", "minimax", "glm", "opus", "claude"):
        add(read_jsonl(TRACES / f"teacher_v4gen_{t}.jsonl"),
            lambda r, t=t: (t, r["meta"].get("task_id")) in g4, 4, "v4gen")
    # bake-off passes (prio 3)
    gb = {(g["teacher"], g["task_id"]) for g in read_jsonl(TEACHER / "graded_bakeoff.jsonl")
          if g["result"] == "PASS"}
    for t in ("deepseek", "minimax", "glm", "opus"):
        add(read_jsonl(TRACES / f"bakeoff_{t}.jsonl"),
            lambda r, t=t: (t, r["meta"].get("task_id")) in gb, 3, "bakeoff")
    # v3 hard negatives (prio 2) — the 6 exact holdout prompts fall to the guard
    add(read_jsonl(TEACHER / "hard_negatives_v3.jsonl"), None, 2, "hard_neg_v3")
    # prior batches + v3 top-up (prio 1)
    passed = format_real.load_graded_pass()
    for pfx in format_real.TRACE_PREFIXES:
        for t in ("glm", "claude"):
            add(read_jsonl(TRACES / f"{pfx}{t}.jsonl"),
                lambda r, t=t: f"{t}:{r['meta'].get('task_id')}" in passed, 1, "prior_batches")
    gt = {g["task_id"] for g in read_jsonl(TEACHER / "graded_v3topup.jsonl")
          if g["result"] == "PASS"}
    add(read_jsonl(TRACES / "teacher_v3topup_glm.jsonl"),
        lambda r: r["meta"].get("task_id") in gt, 1, "v3_topup")
    return out, dict(src_stats)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-tokenize", action="store_true")
    args = ap.parse_args()

    holdout = read_jsonl(HOLDOUT)
    ho_ids = {h["id"] for h in holdout}
    ho_prompts = {h["prompt"].strip().casefold() for h in holdout}
    ho_norms = [(h["prompt"], norm(h["prompt"])) for h in holdout]

    pairs, src_stats = gather()
    pairs.sort(key=lambda pr: -pr[0])            # highest priority first
    guard_drops = {"task_id": 0, "exact_prompt": 0, "near_dup": 0, "dedupe": 0}
    seen_prompts: set[str] = set()
    kept: list[dict] = []
    for prio, r in pairs:
        m = r["meta"]
        p = (r.get("heard") or "").strip()
        key = p.casefold()
        if m.get("task_id") in ho_ids:
            guard_drops["task_id"] += 1
            continue
        if key in ho_prompts:
            guard_drops["exact_prompt"] += 1
            continue
        pn = norm(p)
        if any(jaccard(pn, hn) >= 0.7 for _, hn in ho_norms):
            guard_drops["near_dup"] += 1
            continue
        if key in seen_prompts:
            guard_drops["dedupe"] += 1
            continue
        seen_prompts.add(key)
        kept.append(r)

    pools = {"action": [], "clarify": [], "honest_failure": []}
    for r in kept:
        pools[cat(r)].append(r)
    n_c, n_h = len(pools["clarify"]), len(pools["honest_failure"])
    target_action = int(round((n_c + n_h) * ACTION_SHARE / (1 - ACTION_SHARE)))
    action = pools["action"]
    if len(action) > target_action:
        rng = random.Random(SEED)
        by_tool = defaultdict(list)
        for r in action:
            calls = r.get("tool_calls") or []
            by_tool[calls[0]["name"] if calls else "(chat)"].append(r)
        for v in by_tool.values():
            rng.shuffle(v)
        sel = []
        while len(sel) < target_action and any(by_tool.values()):
            for tool in sorted(by_tool, key=lambda t: -len(by_tool[t])):
                if by_tool[tool] and len(sel) < target_action:
                    sel.append(by_tool[tool].pop())
        action = sel

    final = action + pools["clarify"] + pools["honest_failure"]
    random.Random(SEED).shuffle(final)
    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        for r in final:
            f.write(json.dumps(
                {"text": format_real.render(r), "task_id": r["meta"]["task_id"],
                 "teacher": r["meta"].get("teacher"),
                 "outcome": r["meta"].get("expected_outcome", "success"),
                 "source": r["meta"].get("source_tier") or "batch"},
                ensure_ascii=False) + "\n")

    sha = hashlib.sha256(OUT.read_bytes()).hexdigest()
    mix = Counter(cat(r) for r in final)
    teachers = Counter(r["meta"].get("teacher") or "authored" for r in final)
    manifest = {
        "dataset": OUT.name, "version": "v4", "sha256": sha,
        "n_total": len(final),
        "mix": {k: {"n": mix[k], "pct": round(100 * mix[k] / len(final), 1)}
                for k in ("action", "clarify", "honest_failure")},
        "teachers": dict(teachers), "sources": src_stats,
        "holdout_exclusion": guard_drops,
        "action_downsampled_from": len(pools["action"]),
        "render": "qwen3 no_think multi-turn, assistant-mask markers, utf8-scrub",
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(OUT, BACKUP_DIR / OUT.name)
    shutil.copy2(MANIFEST, BACKUP_DIR / MANIFEST.name)
    print(f"[bank] {OUT.name}: {len(final)} examples  sha256={sha[:16]}…")
    for k in ("action", "clarify", "honest_failure"):
        print(f"[bank]   {k:15s} {mix[k]:4d} ({100*mix[k]/len(final):.1f}%)")
    print(f"[bank] guard drops: {guard_drops}")
    print(f"[bank] backup -> {BACKUP_DIR}")

    if not args.no_tokenize:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained("unsloth/Qwen3-30B-A3B-bnb-4bit",
                                            trust_remote_code=True)
        picks = {}
        for line in OUT.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            picks.setdefault(r["outcome"] if r["outcome"] in
                             ("clarify", "honest_failure") else "action", r)
            if len(picks) == 3:
                break
        log = HERE / "logs" / "format_sample_v4.txt"
        log.parent.mkdir(exist_ok=True)
        chunks = []
        for kind, r in picks.items():
            ids = tok(r["text"], return_tensors=None)["input_ids"]
            ok = tok.decode(ids) == r["text"]
            chunks.append(f"[{kind}] task={r['task_id']} tokens={len(ids)} "
                          f"round_trip_exact={ok}\n{r['text']}\n{'=' * 60}")
        log.write_text("\n".join(chunks), encoding="utf-8")
        print(f"[bank] tokenize sanity -> {log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
