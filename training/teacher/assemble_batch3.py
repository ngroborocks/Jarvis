"""Phase 1 assembly (batch #3): combine all sources -> seed_tasks_batch3.jsonl.

Entity-scrub (firewall: emails/handles/urls -> generic), re-ID sequentially, dedupe
within batch #3 and against batches #1-2, write the human-readable md, and pick a
stratified 20-task Claude overlap (cover source tiers + clarify + honest_failure).
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter

import config

SRC = ["seeds_selfinstruct.jsonl", "seeds_t1b.jsonl", "seeds_t6.jsonl",
       "seeds_t7.jsonl", "seeds_authored_b3.jsonl"]
PRIOR = ["seed_tasks.jsonl", "seed_tasks_batch2.jsonl"]
OUT = config.TEACHER_DIR / "seed_tasks_batch3.jsonl"

_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_HANDLE = re.compile(r"(?<!\w)@\w+")
_URL = re.compile(r"https?://\S+")


def scrub(text: str) -> str:
    if not text:
        return text
    text = _EMAIL.sub("someone@example.com", text)
    text = _URL.sub("", text)
    text = _HANDLE.sub("them", text)
    return text.strip()


def scrub_seed(s: dict) -> dict:
    s["prompt"] = scrub(s["prompt"])
    setup = s.get("setup")
    if isinstance(setup, dict):
        for f in setup.get("files", []):
            f["content"] = scrub(f.get("content", ""))
        for st in setup.get("seed_tools", []):
            st["arg"] = scrub(st.get("arg", ""))
    return s


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (t or "").lower()).strip()


def _key(s: dict) -> str:
    return _norm(s["prompt"]) + "|" + ",".join(sorted(s.get("expected_tools", [])))


def load_prior_keys() -> set:
    keys = set()
    for name in PRIOR:
        p = config.TEACHER_DIR / name
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    keys.add(_key(json.loads(line)))
    return keys


def load_all() -> list[dict]:
    prior = load_prior_keys()
    out, seen = [], set(prior)
    for name in SRC:
        p = config.TEACHER_DIR / name
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            s = scrub_seed(json.loads(line))
            k = _key(s)
            if k in seen:
                continue
            seen.add(k)
            out.append(s)
    for i, s in enumerate(out, 1):
        s["id"] = f"b3-{i:04d}"
    return out


def pick_overlap(seeds: list[dict], n: int = 20) -> list[str]:
    chosen: list[str] = []

    def take(pool, k):
        for s in pool:
            if len(chosen) >= n or k <= 0:
                break
            if s["id"] not in chosen:
                chosen.append(s["id"]); k -= 1

    take([s for s in seeds if s["expected_outcome"] == "clarify"], 4)
    take([s for s in seeds if s["expected_outcome"] == "honest_failure"], 4)
    by_tier: dict[str, list] = {}
    for s in seeds:
        by_tier.setdefault(s["source_tier"], []).append(s)
    for t, pool in by_tier.items():                 # >=1 from each source tier
        take(pool, 1)
    take(sorted(seeds, key=lambda s: s["skill_tag"]), n - len(chosen))
    return chosen[:n]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-list", action="store_true")
    args = ap.parse_args()

    seeds = load_all()
    with open(OUT, "w", encoding="utf-8") as f:
        for s in seeds:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

    overlap = pick_overlap(seeds, 20)
    with open(config.TEACHER_DIR / "overlap_claude_b3.jsonl", "w", encoding="utf-8") as f:
        for s in seeds:
            if s["id"] in overlap:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")

    tiers = Counter(s["source_tier"] for s in seeds)
    outc = Counter(s["expected_outcome"] for s in seeds)
    tools = Counter(t for s in seeds for t in s["expected_tools"])
    with open(config.TEACHER_DIR / "seed_tasks_batch3.md", "w", encoding="utf-8") as f:
        f.write(f"# Batch #3 seed tasks ({len(seeds)})\n\n")
        f.write(f"- source tiers: {dict(tiers)}\n- outcomes: {dict(outc)}\n")
        f.write(f"- distinct tools: {len(tools)}\n- Claude overlap: {sorted(overlap)}\n\n")
        f.write("| id | tier | outcome | skill | prompt | tools |\n|---|---|---|---|---|---|\n")
        for s in seeds:
            f.write(f"| {s['id']} | {s['source_tier']} | {s['expected_outcome']} | "
                    f"{s['skill_tag']} | {s['prompt']} | "
                    f"{', '.join(s['expected_tools']) or '(none)'} |\n")

    print(f"[assemble b3] {len(seeds)} seeds -> {OUT.name}")
    print(f"  tiers={dict(tiers)} outcomes={dict(outc)} tools={len(tools)}")
    print(f"  Claude overlap (20): {sorted(overlap)}")
    if args.dry_list:
        print("[assemble b3] --dry-list STOP")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
