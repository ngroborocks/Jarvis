"""Bank the v5 dataset. RUN AFTER generate_v5.py's generation + grading pass
(it reads teacher/graded_v5.jsonl, produced by grade_v5.py).

Folds train_v4_big.jsonl forward (already-rendered, already holdout-excluded)
and unions it with newly-PASSED, newly-rendered v5 traces. For a task_id with
multiple PASS attempts across the primary -> cross_primary -> opus_rescue
fallback chain, keeps the highest-priority (cheapest tier) PASS. Guards new
rows against golden_holdout.jsonl (exact + Jaccard>=0.7); global dedupe by
rendered user-turn text (v4-folded rows win ties — they're already vetted).

Writes: train_v5_big.jsonl (v4 folded forward + v5 new), train_v5_new_only.jsonl,
per-domain slices train_v5_domainA/B/C.jsonl, category x domain x behavior x
teacher matrix, sha256 manifest, backup to Desktop\\jarvis_dataset_bank\\.

  python bank_dataset_v5.py [--no-tokenize]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "teacher"))

import format_real  # noqa: E402  (reused unchanged: v5 trace shape matches v4's)

TEACHER = HERE / "teacher"
TRACES = HERE.parent / "Jarvis" / "vault" / "traces"
DATA = HERE / "data"
BACKUP_DIR = Path(r"C:\Users\NEILG\Desktop\jarvis_dataset_bank")
HOLDOUT = HERE / "eval" / "golden_holdout.jsonl"
GRADED_V5 = TEACHER / "graded_v5.jsonl"
V4_BIG = DATA / "train_v4_big.jsonl"
SEED = 20260725
_WORD = re.compile(r"[a-z0-9']+")
TIER_PRIORITY = {"primary": 3, "cross_primary": 2, "opus_rescue": 1}
_USER_TURN = re.compile(re.escape(format_real.INSTRUCTION_PART)
                        + r"(.*?)<\|im_end\|>", re.S)


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip()]


def norm(s: str) -> set[str]:
    return set(_WORD.findall(s.casefold()))


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def rendered_prompt_key(text: str) -> str:
    m = _USER_TURN.search(text)
    return (m.group(1).strip().casefold() if m else text[:200].casefold())


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def gather_v5_pass(graded_path: Path) -> tuple[list[dict], dict]:
    """Best (highest-priority tier) PASS trace per task_id, full trace dicts."""
    graded = [g for g in read_jsonl(graded_path) if g.get("result") == "PASS"]
    src_stats: Counter = Counter()
    by_task: dict[str, tuple[int, dict]] = {}
    trace_cache: dict[str, dict[str, dict]] = {}   # trace_file -> {task_id: rec}

    for g in graded:
        tf = g.get("trace_file")
        if tf not in trace_cache:
            idx = {}
            for rec in read_jsonl(TRACES / tf):
                tid = rec.get("meta", {}).get("task_id")
                if tid:
                    idx[tid] = rec
            trace_cache[tf] = idx
        rec = trace_cache[tf].get(g.get("task_id"))
        if rec is None:
            continue
        tier = (g.get("teacher_provenance") or {}).get("tier", "primary")
        prio = TIER_PRIORITY.get(tier, 0)
        tid = g["task_id"]
        if tid not in by_task or prio > by_task[tid][0]:
            by_task[tid] = (prio, rec)
        src_stats[f"v5_pass:{tier}"] += 1

    return [rec for _prio, rec in by_task.values()], dict(src_stats)


def write_rendered(path: Path, recs: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for r in recs:
            m = r["meta"]
            f.write(json.dumps({
                "text": format_real.render(r), "task_id": m["task_id"],
                "teacher": (m.get("teacher_provenance") or {}).get("model"),
                "teacher_tier": (m.get("teacher_provenance") or {}).get("tier"),
                "category": m.get("category"), "domain": m.get("domain"),
                "behavior": m.get("behavior"), "hard": bool(m.get("hard")),
                "source": "v5-gen",
            }, ensure_ascii=False) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-tokenize", action="store_true")
    ap.add_argument("--graded", default=str(GRADED_V5),
                    help="graded_v5.jsonl-shaped file to bank from")
    ap.add_argument("--mock", action="store_true",
                    help="smoke-test mode: writes train_v5_MOCK_* files, skips the "
                    "v4 fold, backs up under a separate _mock_smoketest/ subfolder — "
                    "never touches the real train_v5_big.jsonl or dataset bank")
    args = ap.parse_args()

    if args.mock:
        args.no_tokenize = True     # skip the HF tokenizer download for a fast smoke test
    out_prefix = "train_v5_mock" if args.mock else "train_v5_big"
    domain_prefix = "train_v5_mock_domain" if args.mock else "train_v5_domain"
    new_only_name = "train_v5_mock_new_only.jsonl" if args.mock else "train_v5_new_only.jsonl"
    backup_dir = (BACKUP_DIR / "_mock_smoketest") if args.mock else BACKUP_DIR

    holdout = read_jsonl(HOLDOUT)
    ho_ids = {h["id"] for h in holdout}
    ho_prompts = {h["prompt"].strip().casefold() for h in holdout}
    ho_norms = [(h["prompt"], norm(h["prompt"])) for h in holdout]

    v5_recs, src_stats = gather_v5_pass(Path(args.graded))
    drops = {"task_id": 0, "exact_prompt": 0, "near_dup": 0}
    v5_kept = []
    for r in v5_recs:
        if r["meta"].get("chokepoint") == "fabricated_success":
            drops["task_id"] = drops.get("task_id", 0)
            continue
        p = (r.get("heard") or "").strip()
        key = p.casefold()
        if r["meta"].get("task_id") in ho_ids:
            drops["task_id"] += 1
            continue
        if key in ho_prompts:
            drops["exact_prompt"] += 1
            continue
        if any(jaccard(norm(p), hn) >= 0.7 for _, hn in ho_norms):
            drops["near_dup"] += 1
            continue
        v5_kept.append(r)

    DATA.mkdir(exist_ok=True)
    new_only_path = DATA / new_only_name
    write_rendered(new_only_path, v5_kept)
    v5_rendered = read_jsonl(new_only_path)

    v4_rendered = [] if args.mock else read_jsonl(V4_BIG)
    seen: set[str] = set()
    dedupe_drop = 0
    final: list[dict] = []
    for r in v4_rendered:                        # v4 rows win ties (already vetted)
        key = rendered_prompt_key(r["text"])
        if key in seen:
            dedupe_drop += 1
            continue
        seen.add(key)
        final.append(r)
    for r in v5_rendered:
        key = rendered_prompt_key(r["text"])
        if key in seen:
            dedupe_drop += 1
            continue
        seen.add(key)
        final.append(r)

    main_path = DATA / f"{out_prefix}.jsonl"
    with open(main_path, "w", encoding="utf-8") as f:
        for r in final:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    slice_paths = {}
    for d in "ABC":
        sp = DATA / f"{domain_prefix}{d}.jsonl"
        with open(sp, "w", encoding="utf-8") as f:
            for r in final:
                if r.get("domain") == d:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        slice_paths[d] = sp

    matrix: Counter = Counter()
    for r in v5_kept:
        m = r["meta"]
        matrix[(m.get("category"), m.get("domain"), m.get("behavior"),
               (m.get("teacher_provenance") or {}).get("model"))] += 1
    teachers = Counter(r.get("teacher") or "v4-folded" for r in final)

    manifest = {
        "dataset": main_path.name, "version": "v5",
        "n_total": len(final), "n_v4_folded": len(v4_rendered) - dedupe_drop,
        "n_v5_new": len(v5_rendered),
        "category_domain_behavior_teacher_matrix":
            {f"{c}/{d}/{b}/{t}": n for (c, d, b, t), n in sorted(matrix.items())},
        "teachers": dict(teachers), "sources": src_stats,
        "holdout_exclusion": drops, "cross_run_dedupe_dropped": dedupe_drop,
        "sha256": {main_path.name: sha256(main_path), new_only_path.name:
                   sha256(new_only_path),
                   **{p.name: sha256(p) for p in slice_paths.values()}},
        "render": "qwen3 no_think multi-turn, assistant-mask markers, utf8-scrub "
                  "(format_real.render, reused unchanged from v4)",
    }
    man_path = DATA / f"{out_prefix}.manifest.json"
    man_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    backup_dir.mkdir(parents=True, exist_ok=True)
    for p in [main_path, new_only_path, man_path, *slice_paths.values()]:
        shutil.copy2(p, backup_dir / p.name)

    print(f"[bank-v5] {main_path.name}: {len(final)} examples "
          f"({len(v5_rendered)} new v5, {len(v4_rendered) - dedupe_drop} v4-folded)")
    print(f"[bank-v5] guard drops: {drops}, cross-run dedupe drops: {dedupe_drop}")
    print(f"[bank-v5] teachers: {dict(teachers)}")
    print(f"[bank-v5] backup -> {backup_dir}")

    if not args.no_tokenize and v5_rendered:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained("unsloth/Qwen3-30B-A3B-bnb-4bit",
                                            trust_remote_code=True)
        picks = {}
        for r in v5_rendered:
            picks.setdefault(r["category"], r)
            if len(picks) >= 6:
                break
        log = HERE / "logs" / "format_sample_v5.txt"
        log.parent.mkdir(exist_ok=True)
        chunks = []
        for kind, r in picks.items():
            ids = tok(r["text"], return_tensors=None)["input_ids"]
            ok = tok.decode(ids) == r["text"]
            chunks.append(f"[{kind}] task={r['task_id']} tokens={len(ids)} "
                          f"round_trip_exact={ok}\n{r['text']}\n{'=' * 60}")
        log.write_text("\n".join(chunks), encoding="utf-8")
        print(f"[bank-v5] tokenize sanity -> {log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
