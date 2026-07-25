"""Draw the teacher bake-off's 20-seeds-per-category sample from the already-
banked, already-guarded training/data/v5_seeds/ pools. No new contamination
check needed — every source seed already passed make_v5_seeds.py's holdout
guard at build time; this is a stratified SUBSET draw, not new generation.

Stratification: within each category, the 20 seeds are split across
behaviors using that category's OWN production mix (BEHAVIOR_MIX from
make_v5_seeds.py) — so the bake-off reflects the same behavior distribution
the real run will actually use — then spread across domains A/B/C as evenly
as that behavior's pool allows.

Deterministic (fixed RNG seed, distinct from make_v5_seeds.py's) so the draw
is reproducible: re-running this script reproduces the identical sample,
which is what "reproducible bake-off" requires.

  python draw_bakeoff_seeds.py    -> training/teacher/bakeoff_seeds/{category}.jsonl
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import make_v5_seeds as v5seeds  # noqa: E402  (reuse BEHAVIOR_MIX/split_counts)

SEED_DIR = HERE.parent / "data" / "v5_seeds"
OUT_DIR = HERE / "bakeoff_seeds"
N_PER_CATEGORY = 20
RNG = random.Random(2026_0725_1)   # distinct from make_v5_seeds.py's 20260725


def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip()]


def draw_for_category(cat: str, pool: list[dict], n: int) -> list[dict]:
    counts = v5seeds.split_counts(n, v5seeds.BEHAVIOR_MIX[cat])
    by_behavior: dict[str, list[dict]] = {}
    for s in pool:
        by_behavior.setdefault(s["behavior"], []).append(s)

    out: list[dict] = []
    for behavior, need in counts.items():
        cands = by_behavior.get(behavior, [])
        by_domain: dict[str, list[dict]] = {}
        for s in cands:
            by_domain.setdefault(s["domain"], []).append(s)
        for v in by_domain.values():
            RNG.shuffle(v)
        domains = sorted(by_domain)
        i = 0
        picked = 0
        while picked < need and any(by_domain.values()):
            d = domains[i % len(domains)] if domains else None
            if d and by_domain[d]:
                out.append(by_domain[d].pop())
                picked += 1
            i += 1
            if i > need * 10 + len(domains):    # safety valve, pools ran dry
                break
    return out


def main() -> int:
    OUT_DIR.mkdir(exist_ok=True)
    stats = {"n_per_category": N_PER_CATEGORY, "categories": {}}
    for cat in v5seeds.TARGETS:
        pool = read_jsonl(SEED_DIR / f"{cat}.jsonl")
        drawn = draw_for_category(cat, pool, N_PER_CATEGORY)
        out_path = OUT_DIR / f"{cat}.jsonl"
        with open(out_path, "w", encoding="utf-8") as f:
            for s in drawn:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        bd = Counter((s["behavior"], s["domain"]) for s in drawn)
        stats["categories"][cat] = {
            "n": len(drawn),
            "behavior_domain_matrix": {f"{b}/{d}": bd[(b, d)]
                                       for b in ("action", "clarify", "honest_failure")
                                       for d in "ABC"},
        }
        print(f"[bakeoff-seeds] {cat}: {len(drawn)}/{N_PER_CATEGORY} drawn")

    (OUT_DIR / "draw_stats.json").write_text(json.dumps(stats, indent=2),
                                             encoding="utf-8")
    print(f"[bakeoff-seeds] wrote {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
