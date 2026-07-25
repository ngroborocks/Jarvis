"""v5 teacher bake-off — single entrypoint. Answers: which API model
generates the best v5 training data PER CATEGORY? Every candidate runs the
IDENTICAL 20-seeds/category sample (training/teacher/bakeoff_seeds/) through
the IDENTICAL harness generate_v5.py uses in production — this script spawns
teacher/run_v5_batch.py subprocesses exactly like generate_v5.py does, so
there is no candidate-specific prompt tuning; the comparison is meaningless
otherwise.

  python run_bakeoff.py --dry-run                 # keys/config + cost estimate, no calls
  python run_bakeoff.py --mock-teacher              # 2 seeds/category/candidate, zero API calls
  python run_bakeoff.py                             # the real bake-off (spends real money)
  python run_bakeoff.py --include-opus              # + Opus as a rescue-tier reference point

Output: BAKEOFF_V5_REPORT.md (full matrix + one-line verdict per category)
and bakeoff_provider_map.json ({category: winning provider key}), consumable
by generate_v5.py's --provider-map flag at RELAUNCH time — this script never
changes generate_v5.py's in-code CATEGORY_PROVIDER default itself.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent   # training/teacher/
sys.path.insert(0, str(HERE))

import config  # noqa: E402
import grade_v5  # noqa: E402
import harness  # noqa: E402
import v5_client  # noqa: E402

SEED_DIR = HERE / "bakeoff_seeds"
SHARD_DIR = HERE / "shards_bakeoff"
GRADED_OUT = HERE / "graded_bakeoff_v5.jsonl"
CHECKPOINT_PATH = HERE / "bakeoff_checkpoint.json"
REPORT_PATH = HERE / "BAKEOFF_V5_REPORT.md"
PROVIDER_MAP_PATH = HERE / "bakeoff_provider_map.json"
PY = sys.executable
TRACES = config.TRACES_DIR

def clear_stale_pause() -> None:
    """A leftover PAUSE sentinel from a prior run (esp. a hard-killed one that
    never got to clean up) makes every run_v5_batch.py worker exit 0 WITHOUT
    processing anything — silently, since exit 0 looks identical to a normal
    successful leg. A fresh invocation always means "go", so clear it here
    rather than let it silently no-op the whole bake-off."""
    if config.PAUSE_SENTINEL.exists():
        print(f"[bakeoff] WARNING: stale PAUSE sentinel found at "
              f"{config.PAUSE_SENTINEL} (from a prior interrupted run) — "
              "removing it so this run actually executes")
        config.PAUSE_SENTINEL.unlink()


# qwen dropped from the defaults after the 2026-07-25 bake-off: it was
# DOMINATED in every category — never the winner, and on the categories it
# came closest it was also among the most expensive per pass (drive_path
# $0.0442/pass vs glm $0.0268, recovery_replan $0.0150 vs deepseek $0.0037)
# and the slowest (20.7s median on drive_path). Re-add with
# `--candidates ...,qwen` if you want to re-test it.
CANDIDATES_DEFAULT = ["minimax", "deepseek", "glm", "kimi"]
ALL_CANDIDATES = ["minimax", "deepseek", "glm", "kimi", "qwen"]
CATEGORIES = ["multi_step_plans", "screen_grounded", "drive_path",
             "recovery_replan", "app_resolution", "multi_step_honesty"]


def parse_categories(raw: str | None) -> list[str]:
    if not raw:
        return list(CATEGORIES)
    cats = [c.strip() for c in raw.split(",") if c.strip()]
    unknown = set(cats) - set(CATEGORIES)
    if unknown:
        raise SystemExit(f"--categories: unknown {sorted(unknown)}; "
                         f"valid: {CATEGORIES}")
    return cats


def parse_candidates(raw: str | None) -> list[str]:
    if not raw:
        return list(CANDIDATES_DEFAULT)
    cands = [c.strip() for c in raw.split(",") if c.strip()]
    unknown = set(cands) - set(config.MODELS)
    if unknown:
        raise SystemExit(f"--candidates: unknown {sorted(unknown)}; "
                         f"valid: {sorted(config.MODELS)}")
    return cands


CHECKPOINT_EVERY = 50
OPUS_CAP_USD = 10.0


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def load_all_seeds(cats: list[str] | None = None) -> dict[str, list[dict]]:
    return {cat: read_jsonl(SEED_DIR / f"{cat}.jsonl") for cat in (cats or CATEGORIES)}


# ============================================================== dry-run =====
def dry_run(args) -> int:
    candidates = parse_candidates(args.candidates) + (["opus"] if args.include_opus else [])
    print("[dry-run] validating config, no API calls will be made\n")
    key = harness.openrouter_key()
    print(f"  OPENROUTER_API_KEY: {'present' if key else 'MISSING - set it in Jarvis/.env'}")

    seeds = load_all_seeds(args.category_list)
    total_per_candidate = sum(len(v) for v in seeds.values())
    n_cats = len(args.category_list)
    if total_per_candidate != n_cats * 20:
        print(f"  WARNING: expected {n_cats * 20} bakeoff seeds, "
              f"found {total_per_candidate} — run draw_bakeoff_seeds.py first")
    print(f"\n  categories: {', '.join(args.category_list)}")
    print(f"  seeds per candidate: {total_per_candidate} "
          f"({n_cats} categories x 20)")
    print(f"  candidates: {candidates}")
    for c in candidates:
        print(f"    {c:10s} -> {config.MODELS[c]}")

    est_tin, est_tout = 550 * 4, 90 * 4     # same blended estimate as generate_v5.py
    total_est = 0.0
    for c in candidates:
        model = config.MODELS[c]
        cost = config.price_for(model, est_tin, est_tout) * total_per_candidate
        total_est += cost
        print(f"  {c:10s} estimated cost: ${cost:.3f}")
    print(f"\n  ESTIMATED main bake-off cost: ${total_est:.2f} "
          f"(cap ${args.cap}, warn ${args.cap * 0.6:.0f})")
    if args.include_opus:
        print(f"  + opus reference: up to ${OPUS_CAP_USD:.2f} separately capped")
    print("\n[dry-run] OK - no generation performed")
    return 0


# ============================================================ mock-teacher ==
def mock_run(args) -> int:
    clear_stale_pause()
    candidates = parse_candidates(args.candidates) + (["opus"] if args.include_opus else [])
    limit = args.mock_limit
    print(f"[mock] running {limit} seeds/category/candidate through the FULL "
          f"pipeline, zero real API calls ({len(candidates)} candidates)\n")
    seeds = load_all_seeds(args.category_list)
    SHARD_DIR.mkdir(exist_ok=True)
    prefixes = []
    for cand in candidates:
        combined: list[dict] = []
        for cat in args.category_list:
            combined.extend(seeds[cat][:limit])
        shard = SHARD_DIR / f"mock_{cand}.jsonl"
        with open(shard, "w", encoding="utf-8") as f:
            for s in combined:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        prefix = f"bakeoff_mock_{cand}_"
        prefixes.append((cand, prefix))
        r = subprocess.run(
            [PY, "-u", str(HERE / "run_v5_batch.py"), "--teacher", cand,
             "--tier", "bakeoff", "--mock", "--seeds", str(shard),
             "--prefix", prefix, "--no-ntfy"], cwd=str(HERE))
        if r.returncode != 0:
            print(f"[mock] FAILED generating candidate {cand} (exit {r.returncode})")
            return 1
        print(f"[mock] {cand}: {len(combined)} traces generated "
              f"({limit}/category x {len(args.category_list)} categories)")

    graded_path = HERE / "graded_bakeoff_mock.jsonl"
    graded = grade_all(prefixes, client=None)
    with open(graded_path, "w", encoding="utf-8") as f:
        for g in graded.values():
            f.write(json.dumps(g, ensure_ascii=False) + "\n")
    npass = sum(1 for g in graded.values() if g["result"] == "PASS")
    print(f"\n[mock] graded {len(graded)} traces (mechanical-only): "
          f"{npass} PASS / {len(graded) - npass} FAIL -> {graded_path.name}")

    scored = score(graded, prefixes)
    write_report(scored, candidates,
                total_seeds=len(candidates) * limit * len(args.category_list),
                elapsed_s=0.0, args=args, mock=True)
    print("\n[mock] SMOKE TEST GREEN - full bake-off pipeline (gen -> grade -> "
          "score -> report) ran end-to-end with zero real API calls.")
    return 0


# ============================================================== grading =====
def grade_all(prefixes: list[tuple[str, str]], client, since: str | None = None) -> dict:
    """Mechanically grade every trace for the given (candidate, prefix) list;
    LLM-judge mechanical-passes concurrently. Returns {key: graded_entry}.

    `since`: ISO timestamp; ignore traces older than it. Trace files ACCUMULATE
    across runs, so without this a re-bake's report silently blends the new
    traces with the previous run's — which is exactly what happened on
    2026-07-25, where mixing pre-fix and post-fix traces halved the apparent
    pass rates and picked the wrong winner for two categories."""
    cache: dict[str, dict] = {}
    to_judge: list[tuple[str, dict]] = []
    for cand, prefix in prefixes:
        for rec in read_jsonl(TRACES / f"{prefix}{cand}.jsonl"):
            if since and rec.get("ts", "") < since:
                continue
            m = rec.get("meta", {})
            key = f"{prefix}{cand}:{m.get('task_id')}"
            if key in cache:
                continue
            ok, reasons = grade_v5.mechanical_grade(rec)
            entry = {"id": key, "trace_file": f"{prefix}{cand}.jsonl",
                     "candidate": cand, "task_id": m.get("task_id"),
                     "category": m.get("category"), "domain": m.get("domain"),
                     "behavior": m.get("behavior"),
                     "cost_usd": m.get("cost_reported") or m.get("cost_usd") or 0.0,
                     "wall_s": m.get("wall_s", 0.0),
                     "mechanical": "PASS" if ok else "FAIL",
                     "mechanical_reasons": reasons, "judge": None,
                     "judge_reason": None, "result": "PASS" if ok else "FAIL"}
            cache[key] = entry
            if ok and client is not None:
                to_judge.append((key, rec))
    if to_judge:
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = {ex.submit(grade_v5.llm_judge, rec, client): key
                   for key, rec in to_judge}
            for fut in as_completed(futs):
                key = futs[fut]
                try:
                    jok, jreason = fut.result()
                except Exception as e:  # noqa: BLE001
                    jok, jreason = True, f"judge error, deferred to mechanical ({e})"
                cache[key]["judge"] = "PASS" if jok else "FAIL"
                cache[key]["judge_reason"] = jreason
                cache[key]["result"] = "PASS" if jok else "FAIL"
    return cache


# ============================================================== scoring =====
def score(graded: dict, prefixes: list[tuple[str, str]]) -> dict:
    """{(candidate, category): {n, pass, pass_rate, cost, cost_per_pass,
    median_wall_s, behaviors: {behavior: {n, pass, pass_rate}}}}"""
    cells: dict[tuple[str, str], dict] = {}
    for g in graded.values():
        key = (g["candidate"], g["category"])
        c = cells.setdefault(key, {"n": 0, "pass": 0, "cost": 0.0, "wall_s": [],
                                   "behaviors": defaultdict(lambda: {"n": 0, "pass": 0})})
        c["n"] += 1
        c["cost"] += g["cost_usd"]
        c["wall_s"].append(g["wall_s"])
        b = c["behaviors"][g["behavior"] or "?"]
        b["n"] += 1
        passed = g["result"] == "PASS"
        c["pass"] += passed
        b["pass"] += passed

    for c in cells.values():
        c["pass_rate"] = c["pass"] / c["n"] if c["n"] else 0.0
        c["cost_per_pass"] = (c["cost"] / c["pass"]) if c["pass"] else None
        c["median_wall_s"] = statistics.median(c["wall_s"]) if c["wall_s"] else 0.0
        for b in c["behaviors"].values():
            b["pass_rate"] = b["pass"] / b["n"] if b["n"] else 0.0
        c["behaviors"] = dict(c["behaviors"])
        del c["wall_s"]
    return cells


def _best(rows: list[tuple[str, float, float | None]]) -> str | None:
    """rows: [(candidate, pass_rate, cost_per_pass)] -> highest rate, tie-break
    lowest $/pass."""
    if not rows:
        return None
    return sorted(rows, key=lambda r: (-r[1], r[2] if r[2] is not None
                                       else float("inf")))[0][0]


def winners(cells: dict) -> dict[str, str]:
    """category -> winning candidate: highest pass_rate, tie-break lowest $/pass."""
    by_cat: dict[str, list] = defaultdict(list)
    for (cand, cat), c in cells.items():
        by_cat[cat].append((cand, c["pass_rate"], c["cost_per_pass"]))
    return {cat: _best(rows) for cat, rows in by_cat.items()}


def winners_nested(cells: dict) -> dict[str, dict]:
    """category -> {"_category": overall winner, behavior: winner, ...}.

    The bake-off matrix already shows a model can ace one behavior and flub
    another inside the SAME category (e.g. minimax: screen_grounded clarify
    100% / action 0%), so routing per behavior is strictly more informative
    than one winner per category. The "_category" key is kept as the fallback
    for any (category, behavior) cell with no data.

    A behavior winner is only emitted when that cell actually had attempts;
    behaviors are never invented, so a sparse matrix degrades to the
    category-level fallback rather than guessing.
    """
    by_cat_beh: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for (cand, cat), c in cells.items():
        for beh, b in (c.get("behaviors") or {}).items():
            if b.get("n"):
                cost = (c["cost"] / b["pass"]) if b.get("pass") else None
                by_cat_beh[cat][beh].append((cand, b["pass_rate"], cost))

    flat = winners(cells)
    out: dict[str, dict] = {}
    for cat, overall in flat.items():
        entry = {"_category": overall}
        for beh, rows in by_cat_beh.get(cat, {}).items():
            w = _best(rows)
            if w:
                entry[beh] = w
        out[cat] = entry
    return out


# ============================================================== real run ====
def make_shards(cand_seeds: list[dict], cand: str, n_workers: int) -> list[Path]:
    SHARD_DIR.mkdir(exist_ok=True)
    out = []
    for i in range(n_workers):
        f = SHARD_DIR / f"shard_{cand}{i + 1}.jsonl"
        if not f.exists():
            with open(f, "w", encoding="utf-8") as fh:
                for s in cand_seeds[i::n_workers]:
                    fh.write(json.dumps(s, ensure_ascii=False) + "\n")
        out.append(f)
    return out


def spawn(cand: str, prefix: str, shard: Path, budget: float) -> subprocess.Popen:
    env = dict(os.environ, PYTHONIOENCODING="utf-8",
              TEACHER_SANDBOX_DIR=str(Path(os.environ.get("TEMP", "/tmp"))
                                      / f"jarvis_sbx_{prefix.rstrip('_')}"),
              TEACHER_TASK_TIMEOUT_S="360", TEACHER_BUDGET_USD=str(budget))
    log = SHARD_DIR / f"{prefix.rstrip('_')}.log"
    return subprocess.Popen(
        [PY, "-u", str(HERE / "run_v5_batch.py"), "--teacher", cand,
         "--tier", "bakeoff", "--seeds", str(shard), "--prefix", prefix, "--no-ntfy"],
        cwd=str(HERE), env=env,
        stdout=open(log, "w", encoding="utf-8"), stderr=subprocess.STDOUT)


def real_run(args) -> int:
    clear_stale_pause()
    key = harness.openrouter_key()
    if not key:
        print("no OPENROUTER_API_KEY - cannot run (set it in Jarvis/.env)")
        return 2
    judge_client = None if args.no_judge else v5_client.V5OpenRouterClient(key)
    candidates = parse_candidates(args.candidates) + (["opus"] if args.include_opus else [])

    seeds = load_all_seeds(args.category_list)
    all_pooled = [s for cat in args.category_list for s in seeds[cat]]
    total_seeds = len(all_pooled) * len(candidates)
    t0 = time.time()

    # Trace files accumulate across runs. Grade only traces from THIS run
    # (unless --since overrides), so a scoped re-bake is never blended with the
    # previous run's traces — that blending is what made the 2026-07-25 re-bake
    # report understate the fixes and pick the wrong winner for two categories.
    since = args.since or datetime.now(timezone.utc).isoformat(timespec="seconds")
    log_since = f"grading traces at/after {since}"
    print(f"[bakeoff] {log_since}")

    harness.notify("v5 bake-off", f"START: {len(candidates)} candidates x "
                   f"{len(all_pooled)} seeds ({args.workers_per_candidate} "
                   "workers/candidate)", tags="rocket")

    prefixes = []
    procs = []
    for cand in candidates:
        n_workers = 1 if cand == "opus" else args.workers_per_candidate
        shards = make_shards(all_pooled, cand, n_workers)
        per_worker_budget = round((OPUS_CAP_USD if cand == "opus" else args.cap)
                                  / max(n_workers, 1), 3)
        for i, shard in enumerate(shards, 1):
            prefix = f"bakeoff_{cand}{i}_"
            prefixes.append((cand, prefix))
            procs.append(spawn(cand, prefix, shard, per_worker_budget))

    print(f"[bakeoff] spawned {len(procs)} workers over "
          f"{len(candidates)} candidates x {len(all_pooled)} seeds")
    graded: dict = {}
    last_ckpt = last_half_notified = 0
    try:
        while any(pr.poll() is None for pr in procs):
            time.sleep(15)
            graded = grade_all(prefixes, judge_client, since=since)
            spend = sum(g["cost_usd"] for g in graded.values())
            if len(graded) >= total_seeds // 2 and not last_half_notified:
                last_half_notified = 1
                harness.notify("v5 bake-off", f"halfway: {len(graded)}/{total_seeds} "
                               f"graded, ${spend:.2f} spent", "hourglass")
            if len(graded) - last_ckpt >= CHECKPOINT_EVERY:
                last_ckpt = len(graded)
                CHECKPOINT_PATH.write_text(json.dumps(
                    {"n_graded": len(graded), "spend": spend,
                    "elapsed_min": (time.time() - t0) / 60}, indent=2),
                    encoding="utf-8")
            main_spend = sum(g["cost_usd"] for g in graded.values()
                             if g["candidate"] != "opus")
            if main_spend > args.cap * 0.6:
                harness.notify("v5 bake-off", f"spend ${main_spend:.2f} past warn "
                               f"threshold (${args.cap * 0.6:.0f})", "warning")
            if main_spend > args.cap:
                config.PAUSE_SENTINEL.touch()
                harness.notify("v5 bake-off ABORT", f"spend ${main_spend:.2f} "
                               f"exceeded cap ${args.cap} - PAUSE dropped",
                               "rotating_light")
                break
            opus_spend = sum(g["cost_usd"] for g in graded.values()
                             if g["candidate"] == "opus")
            if opus_spend > OPUS_CAP_USD:
                config.PAUSE_SENTINEL.touch()
                harness.notify("v5 bake-off", f"opus reference spend ${opus_spend:.2f} "
                               f"exceeded its ${OPUS_CAP_USD} cap - PAUSE dropped",
                               "rotating_light")
    except KeyboardInterrupt:
        print("\n[bakeoff] Ctrl+C - touching PAUSE, waiting for in-flight tasks...")
        config.PAUSE_SENTINEL.touch()
        harness.notify("v5 bake-off PAUSED", "operator interrupt", "double_vertical_bar")
        for pr in procs:
            pr.wait(timeout=180)
        return 0
    for pr in procs:
        pr.wait(timeout=600)
    if config.PAUSE_SENTINEL.exists():
        config.PAUSE_SENTINEL.unlink()

    graded = grade_all(prefixes, judge_client, since=since)
    with open(GRADED_OUT, "w", encoding="utf-8") as f:
        for g in graded.values():
            f.write(json.dumps(g, ensure_ascii=False) + "\n")

    scored = score(graded, prefixes)
    write_report(scored, candidates, total_seeds, time.time() - t0, args, mock=False)
    # Nested {category: {_category: X, action: Y, clarify: Z, ...}}. When only
    # a subset of categories was re-baked (--categories), MERGE over whatever
    # map already exists so the healthy categories' winners survive.
    win = winners_nested(scored)
    if PROVIDER_MAP_PATH.exists():
        try:
            prev = json.loads(PROVIDER_MAP_PATH.read_text(encoding="utf-8"))
            kept = sorted(set(prev) - set(win))
            win = {**prev, **win}
            if kept:
                print(f"[bakeoff] merged into existing {PROVIDER_MAP_PATH.name}; "
                      f"kept previous winners for: {', '.join(kept)}")
        except Exception as e:  # noqa: BLE001
            print(f"[bakeoff] could not read previous provider map ({e}); "
                  "writing fresh")
    PROVIDER_MAP_PATH.write_text(json.dumps(win, indent=2), encoding="utf-8")

    spend = sum(g["cost_usd"] for g in graded.values())
    harness.notify("v5 bake-off DONE", f"{len(graded)} traces graded, "
                   f"${spend:.2f} total, winners written to "
                   f"{PROVIDER_MAP_PATH.name}", "checkered_flag")
    harness.notify("v5 bake-off READY", "BAKEOFF_V5_REPORT.md + "
                   "bakeoff_provider_map.json are ready to read", "white_check_mark")
    return 0


def write_report(cells: dict, candidates: list[str], total_seeds: int,
                 elapsed_s: float, args, mock: bool) -> None:
    win = winners(cells)
    lines = [f"# BAKEOFF_V5_REPORT.md{' (MOCK)' if mock else ''}\n",
            f"Generated {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}.\n",
            f"Candidates: {', '.join(candidates)}\n"]

    lines.append("## Verdict\n")
    for cat in getattr(args, "category_list", None) or CATEGORIES:
        w = win.get(cat, "?")
        c = cells.get((w, cat), {})
        lines.append(f"- **{cat}**: {w} (pass rate {100 * c.get('pass_rate', 0):.0f}%, "
                     f"${c.get('cost_per_pass') or 0:.4f}/pass)")
    lines.append("")

    lines.append("## Full matrix\n")
    lines.append("| candidate | category | n | pass | rate | $/pass | median wall_s | "
                 "action rate | clarify rate | honest_failure rate |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for cand in candidates:
        for cat in getattr(args, "category_list", None) or CATEGORIES:
            c = cells.get((cand, cat))
            if not c:
                continue
            beh = c["behaviors"]
            rates = {b: f"{100 * beh[b]['pass_rate']:.0f}%" if b in beh else "-"
                    for b in ("action", "clarify", "honest_failure")}
            cpp = f"${c['cost_per_pass']:.4f}" if c["cost_per_pass"] is not None else "-"
            lines.append(f"| {cand} | {cat} | {c['n']} | {c['pass']} | "
                         f"{100 * c['pass_rate']:.0f}% | {cpp} | "
                         f"{c['median_wall_s']:.1f} | {rates['action']} | "
                         f"{rates['clarify']} | {rates['honest_failure']} |")
    lines.append("")

    total_spend = sum(c["cost"] for c in cells.values())
    lines.append(f"**Total spend:** ${total_spend:.2f}  \n"
                 f"**Elapsed:** {elapsed_s / 60:.1f} min  \n"
                 f"**Seeds:** {total_seeds} ({len(candidates)} candidates x "
                 f"{total_seeds // max(len(candidates), 1)})\n")
    lines.append("## Relaunch with the winners\n")
    lines.append("```\npython generate_v5.py --provider-map "
                 "teacher/bakeoff_provider_map.json\n```\n")
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"[bakeoff] wrote {REPORT_PATH}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mock-teacher", action="store_true")
    ap.add_argument("--mock-limit", type=int, default=2)
    ap.add_argument("--workers-per-candidate", type=int, default=3)
    ap.add_argument("--cap", type=float, default=20.0,
                    help="total $ ceiling across all non-opus candidates "
                    "(warn at 60%% of this)")
    ap.add_argument("--include-opus", action="store_true",
                    help="also run Opus as a rescue-tier reference point "
                    "(separately capped at $10, default OFF)")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--categories", default=None,
                    help="comma-separated subset to re-bake, e.g. "
                    "screen_grounded,drive_path,recovery_replan "
                    "(default: all six)")
    ap.add_argument("--since", default=None,
                    help="only grade traces at/after this ISO timestamp "
                    "(default: this run's start; set it to re-score an "
                    "earlier run from accumulated trace files)")
    ap.add_argument("--candidates", default=None,
                    help=f"comma-separated candidate override (default: "
                    f"{','.join(CANDIDATES_DEFAULT)}; qwen dropped as dominated)")
    args = ap.parse_args()
    args.category_list = parse_categories(args.categories)
    if args.categories:
        print(f"[categories] restricted to: {', '.join(args.category_list)}")

    if args.dry_run:
        return dry_run(args)
    if args.mock_teacher:
        return mock_run(args)
    return real_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
