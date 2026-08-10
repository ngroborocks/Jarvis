"""Feed one tier's raw items through the distillery -> seeds_<tier>.jsonl.

Cross-tier dedupe: seeds the distillery with batch #1 seeds + every OTHER tier's
current seeds. Continuous IDs across tiers. Cumulative skill-gap ledger.

  python run_tier.py --tier t1 --target 60 --cap 400
Degrades gracefully: a blocked/failed source or a credit halt logs, saves partials,
and exits 0 (Phase 9 fills any shortfall from Tier 1).
"""
from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path

import config
import distill_tasks
import harness

TIERS = {
    "t1": "sources.tier1_massive",
    "t2": "sources.tier2_templates",
    "t3": "sources.tier3_reddit",
    "t1b": "sources.tier1b_massive_unsampled",
    "t6": "sources.tier6_smartlane",
    "t7": "sources.tier7_web",
}


def _seed_file(tier: str) -> Path:
    return config.TEACHER_DIR / f"seeds_{tier}.jsonl"


def _other_seed_files(tier: str) -> list[Path]:
    files = [config.SEED_JSONL]                      # batch #1 (dedupe target)
    for other in TIERS:
        if other != tier and _seed_file(other).exists():
            files.append(_seed_file(other))
    # authored failure/clarify seeds, if already written (Phase 6)
    auth = config.TEACHER_DIR / "seeds_authored.jsonl"
    if auth.exists():
        files.append(auth)
    return files


def _count(path: Path) -> int:
    return sum(1 for l in path.read_text(encoding="utf-8").splitlines() if l.strip()) \
        if path.exists() else 0


def merge_gap(d: distill_tasks.Distillery) -> None:
    gj = config.TEACHER_DIR / "skill_gap.json"
    cum = json.loads(gj.read_text(encoding="utf-8")) if gj.exists() else {}
    for cap, n in d.gap.items():
        e = cum.setdefault(cap, {"count": 0, "tiers": []})
        e["count"] += n
        for t in d.gap_tiers.get(cap, []):
            if t not in e["tiers"]:
                e["tiers"].append(t)
    gj.write_text(json.dumps(cum, indent=2), encoding="utf-8")
    rows = sorted(cum.items(), key=lambda kv: -kv[1]["count"])
    with open(config.TEACHER_DIR / "skill_gap_ledger.md", "w", encoding="utf-8") as f:
        f.write("# Skill-gap ledger — capabilities users want that no current tool "
                "covers\n\nFrequency-ranked. Capability descriptions only; no verbatim "
                "source text, usernames, or quotes.\n\n")
        f.write("| # | count | source tiers | capability |\n|---|------:|---|---|\n")
        for i, (cap, e) in enumerate(rows, 1):
            f.write(f"| {i} | {e['count']} | {','.join(e['tiers'])} | {cap} |\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", required=True, choices=list(TIERS))
    ap.add_argument("--target", type=int, required=True)
    ap.add_argument("--cap", type=int, default=400)
    args = ap.parse_args()

    key = harness.openrouter_key()
    if not key:
        print("no OPENROUTER_API_KEY")
        return 2

    try:
        mod = importlib.import_module(TIERS[args.tier])
        items = mod.fetch_items(args.cap)
        print(f"[{args.tier}] fetched {len(items)} raw items")
    except Exception as e:  # noqa: BLE001 — source blocked/failed: degrade gracefully
        harness.notify("Teacher batch2", f"SOURCE {args.tier} failed: {e}. "
                       "Reallocating quota to Tier 1.", tags="warning")
        print(f"[{args.tier}] fetch failed: {e}")
        return 0

    d = distill_tasks.Distillery(key)
    d.seed_prior(_other_seed_files(args.tier))
    start_id = 1 + sum(_count(f) for f in _other_seed_files(args.tier)
                       if f.name.startswith("seeds_"))

    try:
        seeds = d.process(items, args.target, max_items=args.cap, start_id=start_id)
    except RuntimeError as e:  # credit halt
        harness.notify("Teacher batch2", f"Tier {args.tier} HALT: {e}", tags="rotating_light")
        seeds = []

    with open(_seed_file(args.tier), "w", encoding="utf-8") as f:
        for s in seeds:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    merge_gap(d)

    print(f"[{args.tier}] stats={dict(d.stats)} accepted={len(seeds)} "
          f"gap={len(d.gap)} cost=${d.cost:.3f}")
    harness.notify("Teacher batch2", f"Tier {args.tier}: {len(seeds)} seeds accepted "
                   f"(target {args.target}), ${d.cost:.3f}", tags="bar_chart")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
