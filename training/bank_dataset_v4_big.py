"""Phase-4 (v4-big): bank the domain+category tagged dataset. RUN AFTER
gen_v4_big.py completes (it writes teacher/graded_v4big.jsonl).

Assembles train_v4_big.jsonl from:
  - v4-big generation passes (main shards + opus-fallback, chokepoint-clean)
  - v3 hard-negative SIBLINGS (the 6 exact holdout prompts fall to the guard)
  - prior clean passes (batches 1-3, v3 top-up, bake-off) as extra action/
    clarify/hf mass — domain derived where the trace lacks a tag

Guard: holdout by id + exact prompt + Jaccard>=0.7; global exact-prompt dedupe
(newest source wins). Mix: action downsampled (tool-diversity round-robin)
toward ~40/30/30. Renders Qwen3 no_think multi-turn via format_real.render.
Also writes per-domain slices train_v4_domainA/B/C.jsonl (each keeps its own
category mix) for the specialist experiment, a manifest with per-file sha256,
and copies everything to Desktop\\jarvis_dataset_bank\\. DATA PREP ONLY.

  python bank_dataset_v4_big.py [--no-tokenize]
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
DATA = HERE / "data"
BACKUP_DIR = Path(r"C:\Users\NEILG\Desktop\jarvis_dataset_bank")
HOLDOUT = HERE / "eval" / "golden_holdout.jsonl"
DOMAIN_MAP = json.loads((DATA / "domain_map.json").read_text(encoding="utf-8"))
TOOL_DOMAIN = {t: d for d, spec in DOMAIN_MAP["domains"].items()
               for t in spec["tools"]}
THEME_DOMAIN = DOMAIN_MAP["nontool_theme_domains"]
ACTION_SHARE = 0.40
SEED = 20260715
_WORD = re.compile(r"[a-z0-9']+")
_A_W = re.compile(r"\b(window|scene|obs|screen|app|stream|monitor|click|volume|"
                  r"playlist|station|layout)\b", re.I)
_B_W = re.compile(r"\b(file|folder|note|task|journal|remind|flashcard|card|"
                  r"contact|vault|list|save|read|doc|spreadsheet|delete|trash)\b", re.I)

V4BIG_PREFIXES = ([("deepseek", f"v4big_d{i}_") for i in range(1, 8)]
                  + [("minimax", f"v4big_m{i}_") for i in range(1, 4)]
                  + [("opus", "v4big_opusfb_")])


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip()]


def norm(s: str) -> set[str]:
    return set(_WORD.findall(s.casefold()))


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def cat_of(rec: dict) -> str:
    c = rec["meta"].get("category")
    if c in ("action", "clarify", "honest_failure"):
        return c
    o = rec["meta"].get("expected_outcome", "success")
    return o if o in ("clarify", "honest_failure") else "action"


def domain_of(rec: dict) -> str:
    d = rec["meta"].get("domain")
    if d in ("A", "B", "C"):
        return d
    calls = [c["name"] for c in (rec.get("tool_calls") or [])
             if c.get("name") in TOOL_DOMAIN]
    exp = [t for t in (rec["meta"].get("expected_tools") or []) if t in TOOL_DOMAIN]
    pool = calls or exp
    if pool:
        return Counter(TOOL_DOMAIN[t] for t in pool).most_common(1)[0][0]
    tag = rec["meta"].get("skill_tag") or ""
    for theme, d in THEME_DOMAIN.items():
        if tag.startswith(theme.split("/")[0]):
            return d
    p = rec.get("heard") or ""
    if _A_W.search(p):
        return "A"
    if _B_W.search(p):
        return "B"
    return "C"


def gather() -> tuple[list[tuple[int, dict]], dict]:
    src: Counter = Counter()
    out: list[tuple[int, dict]] = []

    def add(recs, ok_fn, prio, label, teacher_tag=None):
        for r in recs:
            if r["meta"].get("chokepoint") == "fabricated_success":
                src[f"{label}:chokepoint_excluded"] += 1
                continue
            if ok_fn and not ok_fn(r):
                continue
            if teacher_tag:
                r["meta"]["teacher"] = teacher_tag
            out.append((prio, r))
            src[label] += 1

    gbig = {(g["prefix"], g["task_id"]) for g in read_jsonl(TEACHER / "graded_v4big.jsonl")
            if g["result"] == "PASS"}
    for teacher, prefix in V4BIG_PREFIXES:
        add(read_jsonl(TRACES / f"{prefix}{teacher}.jsonl"),
            lambda r, p=prefix: (p, r["meta"]["task_id"]) in gbig, 5,
            "v4big" if "opusfb" not in prefix else "v4big_opus_fallback",
            teacher_tag="opus-fallback" if "opusfb" in prefix else None)

    gb = {(g["teacher"], g["task_id"]) for g in read_jsonl(TEACHER / "graded_bakeoff.jsonl")
          if g["result"] == "PASS"}
    for t in ("deepseek", "minimax", "glm", "opus"):
        add(read_jsonl(TRACES / f"bakeoff_{t}.jsonl"),
            lambda r, t=t: (t, r["meta"]["task_id"]) in gb, 3, "bakeoff")

    add(read_jsonl(TEACHER / "hard_negatives_v3.jsonl"), None, 2, "hard_neg_v3")

    passed = format_real.load_graded_pass()
    for pfx in format_real.TRACE_PREFIXES:
        for t in ("glm", "claude"):
            add(read_jsonl(TRACES / f"{pfx}{t}.jsonl"),
                lambda r, t=t: f"{t}:{r['meta'].get('task_id')}" in passed, 1,
                "prior_batches")
    gt = {g["task_id"] for g in read_jsonl(TEACHER / "graded_v3topup.jsonl")
          if g["result"] == "PASS"}
    add(read_jsonl(TRACES / "teacher_v3topup_glm.jsonl"),
        lambda r: r["meta"].get("task_id") in gt, 1, "v3_topup")
    return out, dict(src)


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_rendered(path: Path, recs: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(
                {"text": format_real.render(r), "task_id": r["meta"]["task_id"],
                 "teacher": r["meta"].get("teacher"),
                 "category": cat_of(r), "domain": domain_of(r),
                 "hard": bool(r["meta"].get("hard")
                              or (r["meta"].get("skill_tag") or "").startswith("hard/")),
                 "source": r["meta"].get("source_tier") or "batch"},
                ensure_ascii=False) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-tokenize", action="store_true")
    args = ap.parse_args()

    holdout = read_jsonl(HOLDOUT)
    ho_ids = {h["id"] for h in holdout}
    ho_prompts = {h["prompt"].strip().casefold() for h in holdout}
    ho_norms = [(h["prompt"], norm(h["prompt"])) for h in holdout]

    pairs, src_stats = gather()
    pairs.sort(key=lambda pr: -pr[0])
    drops = {"task_id": 0, "exact_prompt": 0, "near_dup": 0, "dedupe": 0}
    seen: set[str] = set()
    kept: list[dict] = []
    for prio, r in pairs:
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
        if key in seen:
            drops["dedupe"] += 1
            continue
        seen.add(key)
        kept.append(r)

    pools = {"action": [], "clarify": [], "honest_failure": []}
    for r in kept:
        pools[cat_of(r)].append(r)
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
    DATA.mkdir(exist_ok=True)
    main_path = DATA / "train_v4_big.jsonl"
    write_rendered(main_path, final)

    slice_paths = {}
    for d in "ABC":
        sp = DATA / f"train_v4_domain{d}.jsonl"
        write_rendered(sp, [r for r in final if domain_of(r) == d])
        slice_paths[d] = sp

    matrix = Counter((cat_of(r), domain_of(r)) for r in final)
    teachers = Counter(r["meta"].get("teacher") or "authored" for r in final)
    hard_n = sum(1 for r in final
                 if (r["meta"].get("skill_tag") or "").startswith("hard/")
                 or r["meta"].get("hard"))
    manifest = {
        "dataset": main_path.name, "version": "v4-big",
        "n_total": len(final), "hard_traces": hard_n,
        "matrix": {f"{c}/{d}": matrix[(c, d)]
                   for c in ("action", "clarify", "honest_failure") for d in "ABC"},
        "mix_pct": {c: round(100 * sum(matrix[(c, d)] for d in "ABC")
                             / len(final), 1)
                    for c in ("action", "clarify", "honest_failure")},
        "teachers": dict(teachers), "sources": src_stats,
        "holdout_exclusion": drops,
        "action_downsampled_from": len(pools["action"]),
        "sha256": {main_path.name: sha256(main_path),
                   **{p.name: sha256(p) for p in slice_paths.values()}},
        "render": "qwen3 no_think multi-turn, assistant-mask markers, utf8-scrub",
    }
    man_path = DATA / "train_v4_big.manifest.json"
    man_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    for p in [main_path, man_path, *slice_paths.values()]:
        shutil.copy2(p, BACKUP_DIR / p.name)

    print(f"[bank] {main_path.name}: {len(final)} examples ({hard_n} hard)")
    print("[bank] category x domain matrix:")
    for c in ("action", "clarify", "honest_failure"):
        print(f"  {c:15s} " + "  ".join(f"{d}={matrix[(c, d)]:4d}" for d in "ABC"))
    print(f"[bank] guard drops: {drops}")
    print(f"[bank] teachers: {dict(teachers)}")
    print(f"[bank] backup -> {BACKUP_DIR}")

    if not args.no_tokenize:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained("unsloth/Qwen3-30B-A3B-bnb-4bit",
                                            trust_remote_code=True)
        picks = {}
        for line in main_path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            picks.setdefault(r["category"], r)
            if len(picks) == 3:
                break
        log = HERE / "logs" / "format_sample_v4big.txt"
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
