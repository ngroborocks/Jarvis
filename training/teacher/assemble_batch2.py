"""Phase 9 assembly — combine tier + authored seeds into the final batch-2 set.

Re-IDs everything sequentially (b2-0001..), does a final cross-source dedupe, writes
seed_tasks_batch2.jsonl + seed_tasks_batch2.md, and selects the fixed 20-task Claude
overlap (stratified to cover every tier + both failure types). --dry-list stops after
writing so an operator can veto before the run.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter

import config

SEED_FILES = ["seeds_t1.jsonl", "seeds_t2.jsonl", "seeds_t3.jsonl", "seeds_authored.jsonl"]


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (t or "").lower()).strip()


def load_all() -> list[dict]:
    out, seen = [], set()
    for name in SEED_FILES:
        p = config.TEACHER_DIR / name
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            s = json.loads(line)
            key = _norm(s["prompt"]) + "|" + ",".join(sorted(s.get("expected_tools", [])))
            if key in seen:
                continue
            seen.add(key)
            out.append(s)
    # re-ID sequentially to avoid cross-tier collisions
    for i, s in enumerate(out, 1):
        s["id"] = f"b2-{i:04d}"
    return out


def pick_overlap(seeds: list[dict], n: int = 20) -> list[str]:
    """Stratified 20-task Claude overlap: cover every tier + both failure types."""
    by_tier: dict[str, list[dict]] = {}
    for s in seeds:
        by_tier.setdefault(s.get("source_tier", "?"), []).append(s)
    chosen: list[str] = []

    def take(pool, k):
        for s in pool:
            if len(chosen) >= n or k <= 0:
                break
            if s["id"] not in chosen:
                chosen.append(s["id"])
                k -= 1

    # both failure types from AUTHORED
    auth = by_tier.get("AUTHORED", [])
    take([s for s in auth if s["expected_outcome"] == "honest_failure"], 4)
    take([s for s in auth if s["expected_outcome"] == "clarify"], 3)
    # every template seed (small tier)
    for t, pool in by_tier.items():
        if t.startswith("T2"):
            take(pool, len(pool))
    # fill the rest from T1 (MASSIVE), varied across skill tags
    t1 = sorted(by_tier.get("T1-MASSIVE", []), key=lambda s: s["skill_tag"])
    take(t1, n - len(chosen))
    # if still short, top up from anything
    take(seeds, n - len(chosen))
    return chosen[:n]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-list", action="store_true")
    args = ap.parse_args()

    seeds = load_all()
    with open(config.SEED_JSONL_B2, "w", encoding="utf-8") as f:
        for s in seeds:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

    overlap = pick_overlap(seeds, 20)
    overlap_seeds = [s for s in seeds if s["id"] in overlap]
    with open(config.TEACHER_DIR / "overlap_claude.jsonl", "w", encoding="utf-8") as f:
        for s in overlap_seeds:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

    tiers = Counter(s["source_tier"] for s in seeds)
    outcomes = Counter(s["expected_outcome"] for s in seeds)
    tools = Counter(t for s in seeds for t in s["expected_tools"])
    with open(config.TEACHER_DIR / "seed_tasks_batch2.md", "w", encoding="utf-8") as f:
        f.write(f"# Batch #2 seed tasks ({len(seeds)})\n\n")
        f.write(f"- source tiers: {dict(tiers)}\n")
        f.write(f"- expected outcomes: {dict(outcomes)}\n")
        f.write(f"- distinct tools exercised: {len(tools)}\n")
        f.write(f"- Claude overlap (20): {sorted(overlap)}\n\n")
        f.write("| id | tier | outcome | skill | prompt | expected tools | opt |\n")
        f.write("|----|------|---------|-------|--------|----------------|-----|\n")
        for s in seeds:
            et = ", ".join(s["expected_tools"]) or "(none)"
            f.write(f"| {s['id']} | {s['source_tier']} | {s['expected_outcome']} | "
                    f"{s['skill_tag']} | {s['prompt']} | {et} | "
                    f"{'Y' if s['tool_optional'] else ''} |\n")

    print(f"[assemble] {len(seeds)} seeds -> {config.SEED_JSONL_B2.name}")
    print(f"[assemble] tiers={dict(tiers)} outcomes={dict(outcomes)} "
          f"distinct_tools={len(tools)}")
    print(f"[assemble] Claude overlap (20): {sorted(overlap)}")
    if args.dry_list:
        print("[assemble] --dry-list: STOP for operator veto before the run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
