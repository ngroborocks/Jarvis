"""v5 dataset generation — THE single entrypoint. See training/RUN_V5.md for
the operator sequence. Unattended once launched: generate -> grade -> bank ->
report, with ntfy milestones. No Claude involvement at runtime.

  python generate_v5.py --dry-run           # validate config + print cost estimate, no calls
  python generate_v5.py --mock-teacher       # 5 seeds/category, zero real API calls, proves plumbing
  python generate_v5.py                      # the real run (spends real money)

Architecture: CONCURRENT provider pools as separate worker PROCESSES (see
teacher/v5_client.py's docstring for why processes, not asyncio, given the
sandbox's shared-vault-path constraint) — MiniMax-M3 works drive_path /
recovery_replan / app_resolution, DeepSeek-V4-Flash works multi_step_plans /
screen_grounded / multi_step_honesty, both pools running simultaneously.
Seeds a shard's provider FAILS on retry through the OTHER primary provider
(cross_primary), then anything still failing gets ONE Claude Opus rescue
attempt, hard-capped at $40 (ntfy warning at $25). Resumable by construction:
re-running the same command skips whatever's already in the per-shard
progress files / trace files (see teacher/run_v5_batch.py) — there's no
separate --resume flag to pass. Ctrl+C touches the PAUSE sentinel so in-flight
tasks finish cleanly before workers exit; press it once and give it a minute.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from itertools import zip_longest
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEACHER = HERE / "teacher"
sys.path.insert(0, str(TEACHER))

import config  # noqa: E402
import grade_v5  # noqa: E402
import harness  # noqa: E402
import v5_client  # noqa: E402

EXIT_CREDIT_HALT = config.EXIT_CREDIT_HALT
# Traces at/after this landed under the fixed (scene-aware) harness; earlier
# ones are scene-blind era and are excluded from rate measurement + banking.
POSTFIX_TS = "2026-07-25T07:30:00"

SEED_DIR = HERE / "data" / "v5_seeds"
SHARD_DIR = TEACHER / "shards_v5"
GRADED_OUT = TEACHER / "graded_v5.jsonl"
SUMMARY_PATH = TEACHER / "generate_v5_summary.json"
CHECKPOINT_PATH = TEACHER / "generate_v5_checkpoint.json"
PY = sys.executable
TRACES = config.TRACES_DIR

CATEGORY_PROVIDER = {
    "multi_step_plans": "deepseek", "screen_grounded": "deepseek",
    "drive_path": "minimax", "recovery_replan": "minimax",
    "app_resolution": "minimax", "multi_step_honesty": "deepseek",
}
# {(category, behavior): provider} — populated ONLY by --provider-map. Empty by
# default, so with no override every seed routes by CATEGORY_PROVIDER exactly
# as before.
BEHAVIOR_PROVIDER: dict[tuple[str, str], str] = {}


PASS_TARGETS = {"multi_step_plans": 2400, "screen_grounded": 3000, "drive_path": 1000,
                "recovery_replan": 1200, "app_resolution": 600, "multi_step_honesty": 800}
CHECKPOINT_EVERY = 200
STALL_ALERT_S = 20 * 60
OPUS_WARN_USD = 25.0
OPUS_CAP_USD = 40.0


def clear_stale_pause() -> None:
    """A leftover PAUSE sentinel from a prior run (esp. a hard-killed one that
    never got to clean up) makes every run_v5_batch.py worker exit 0 WITHOUT
    processing anything — silently, since exit 0 looks identical to a normal
    successful leg. A fresh invocation always means "go", so clear it here
    rather than let it silently no-op the whole run."""
    if config.PAUSE_SENTINEL.exists():
        print(f"[gen] WARNING: stale PAUSE sentinel found at "
              f"{config.PAUSE_SENTINEL} (from a prior interrupted run) — "
              "removing it so this run actually executes")
        config.PAUSE_SENTINEL.unlink()


# Preference order for the cross_primary fallback tier. Generalizes past the
# original two-provider (deepseek/minimax) design so a --provider-map that
# assigns a category to any bake-off winner (glm/kimi/qwen/...) still has a
# sane "try a different provider" fallback — first entry that isn't the
# primary wins, which reproduces the original deepseek<->minimax behavior
# exactly when CATEGORY_PROVIDER is untouched.
CROSS_PREFERENCE = ["deepseek", "minimax", "glm", "kimi", "qwen"]


def other_primary(p: str) -> str:
    for cand in CROSS_PREFERENCE:
        if cand != p:
            return cand
    return p


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def load_all_seeds(only: list[str] | None = None) -> dict[str, list[dict]]:
    cats = only or list(CATEGORY_PROVIDER)
    return {cat: read_jsonl(SEED_DIR / f"{cat}.jsonl") for cat in cats}


def parse_categories(raw: str | None) -> list[str] | None:
    """--categories a,b,c -> validated list, or None for all."""
    if not raw:
        return None
    cats = [c.strip() for c in raw.split(",") if c.strip()]
    unknown = set(cats) - set(CATEGORY_PROVIDER)
    if unknown:
        raise SystemExit(f"--categories: unknown {sorted(unknown)}; "
                         f"valid: {sorted(CATEGORY_PROVIDER)}")
    return cats


# ============================================================== dry-run =====
def dry_run(args) -> int:
    print("[dry-run] validating config, no API calls will be made\n")
    key = harness.openrouter_key()
    print(f"  OPENROUTER_API_KEY: {'present' if key else 'MISSING - set it in Jarvis/.env'}")
    harness.prepare_env()
    try:
        registry, _honesty = harness.load_registry()
        tools = harness.build_tool_schema(registry)
        import simulator
        print(f"  tool registry OK: {len(tools)} base tools + "
              f"{len(simulator.SCREEN_TOOL_SCHEMA)} screen tools")
    except Exception as e:  # noqa: BLE001
        print(f"  REGISTRY LOAD FAILED: {e}")
        return 1

    seeds = load_all_seeds(getattr(args, 'category_list', None))
    total_seeds = sum(len(v) for v in seeds.values())
    print(f"\n  seed pool: {total_seeds} total across {len(seeds)} categories")
    for cat, recs in seeds.items():
        target = PASS_TARGETS[cat]
        routed = sorted({provider_for_seed(s) for s in recs}) or [CATEGORY_PROVIDER[cat]]
        prov = routed[0] if len(routed) == 1 else "+".join(routed)
        print(f"    {cat:20s} {len(recs):6d} seeds  primary={prov:20s} "
              f"target_passes={target}")
    if not total_seeds:
        print("  NO SEEDS FOUND - run teacher/make_v5_seeds.py first")
        return 1

    providers = routed_providers(seeds)
    plan = ", ".join(f"{p} x{workers_for_provider(p, args)}" for p in providers)
    print(f"\n  concurrency plan: {plan} (simultaneous)")
    print(f"  fallback chain: primary -> cross_primary -> opus_rescue "
          f"(cap ${OPUS_CAP_USD}, warn ${OPUS_WARN_USD})")
    print(f"  main run budget cap: ${args.cap}")

    # rough cost estimate: assume ~4 turns/task avg, ~550 prompt + 90 completion
    # tokens/turn (screen categories run longer chains than base-tool ones —
    # this is a single blended estimate, not per-category).
    est_tin, est_tout = 550 * 4, 90 * 4
    per_provider_cost: dict[str, float] = {}
    for cat, recs in seeds.items():
        for s in recs:
            prov = provider_for_seed(s)
            c = config.price_for(config.MODELS[prov], est_tin, est_tout)
            per_provider_cost[prov] = per_provider_cost.get(prov, 0.0) + c
    total_est = sum(per_provider_cost.values())
    print(f"\n  ESTIMATED cost (main legs, ~4 turns/task avg): ${total_est:.2f}")
    for prov, c in per_provider_cost.items():
        print(f"    {prov}: ${c:.2f}")
    print(f"  + opus rescue budget: up to ${OPUS_CAP_USD:.2f}")
    print(f"  ~ TOTAL PLAUSIBLE RANGE: ${total_est:.2f} - ${total_est + OPUS_CAP_USD:.2f}")

    project_from_observed(seeds, args)
    print("\n[dry-run] OK - no generation performed")
    return 0


def observed_stats() -> tuple[dict, dict, int]:
    """Measured single-shot pass rates and $/trace from the traces already on
    disk, POST-fix only. Returns ({(cat,beh): (passes, attempts)},
    {model: $/trace}, n_traces)."""
    import grade_v5
    rates: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])
    cost: dict[str, list] = defaultdict(lambda: [0.0, 0])
    n = 0
    for p in sorted(TRACES.glob("v5_*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("ts", "") < POSTFIX_TS:
                continue
            m = rec.get("meta", {})
            ok, _ = grade_v5.mechanical_grade(rec)
            r = rates[(m.get("category"), m.get("behavior"))]
            r[0] += ok
            r[1] += 1
            c = cost[(m.get("teacher_provenance") or {}).get("model", "?")]
            c[0] += m.get("cost_reported") or m.get("cost_usd") or 0.0
            c[1] += 1
            n += 1
    return ({k: tuple(v) for k, v in rates.items()},
            {k: v[0] / v[1] for k, v in cost.items() if v[1]}, n)


def project_from_observed(seeds: dict[str, list[dict]], args) -> None:
    """Print honest volume + cost projections at SINGLE-SHOT rates measured
    from traces already on disk, counting only seeds not yet attempted."""
    try:
        rates, percall, n_tr = observed_stats()
    except Exception as e:  # noqa: BLE001
        print(f"\n  (no observed-rate projection: {e})")
        return
    if not n_tr:
        print("\n  (no prior post-fix traces on disk — cannot project from "
              "measured rates yet)")
        return

    done = Counter()
    for (cat, beh), (_p, a) in rates.items():
        done[(cat, beh)] = a
    blended_cost = (sum(percall.values()) / len(percall)) if percall else 0.002
    fallback = {"action": 0.55, "clarify": 0.60, "honest_failure": 0.35}

    print(f"\n  PROJECTION from {n_tr} measured post-fix traces "
          "(SINGLE-SHOT rates, seeds not yet attempted):")
    print(f"  {'category':20s} {'remain':>7} {'proj+banked':>12} {'floor60%':>9}  {'$est':>7}")
    total_cost = 0.0
    total_remaining = 0
    for cat, recs in seeds.items():
        comp = Counter(s.get("behavior") for s in recs)
        proj = 0.0
        cost_c = 0.0
        remain_c = 0
        for beh, n_seeds in comp.items():
            attempted = done.get((cat, beh), 0)
            remain = max(0, n_seeds - attempted)
            remain_c += remain
            p, a = rates.get((cat, beh), (0, 0))
            rate = (p / a) if a else fallback.get(beh, 0.5)
            proj += remain * rate
            prov = provider_for_seed({"category": cat, "behavior": beh})
            cost_c += remain * percall.get(config.MODELS[prov], blended_cost)
        banked = sum(p for (c, _b), (p, _a) in rates.items() if c == cat)
        floor = 0.6 * PASS_TARGETS[cat]
        total_cost += cost_c
        total_remaining += remain_c
        flag = "" if (proj + banked) >= floor else "  << SHORT of floor"
        print(f"  {cat:20s} {remain_c:7d} {proj + banked:12.0f} {floor:9.0f}  "
              f"${cost_c:6.2f}{flag}")
    print(f"  {'TOTAL':20s} {total_remaining:7d} {'':12s} {'':9s}  ${total_cost:6.2f}")
    if args.retry_failures:
        print(f"  + --retry-failures (one bounded pass): ~${total_cost * 0.4:.2f} "
              f"-> ~${total_cost * 1.4:.2f}")
    worst = total_cost * (1.4 if args.retry_failures else 1.0)
    if worst > 60:
        print(f"\n  !! WARNING: projected spend ~${worst:.2f} EXCEEDS the ~$60 "
              "guideline. Review routing before launching.")


def _stratified_sample(recs: list[dict], n: int) -> list[dict]:
    """Round-robin across behaviors (action/clarify/honest_failure) so a small
    sample still exercises all three instead of just whichever was written
    first in the seed file."""
    by_behavior: dict[str, list[dict]] = {}
    for r in recs:
        by_behavior.setdefault(r.get("behavior", "action"), []).append(r)
    out: list[dict] = []
    i = 0
    behaviors = list(by_behavior)
    while len(out) < n and any(by_behavior.values()):
        b = behaviors[i % len(behaviors)]
        if by_behavior[b]:
            out.append(by_behavior[b].pop(0))
        i += 1
    return out


# ============================================================ mock-teacher ==
def mock_run(args) -> int:
    clear_stale_pause()
    print(f"[mock] running {args.mock_limit} seeds/category through the FULL "
          "pipeline (gen -> grade -> bank), zero real API calls\n")
    seeds = load_all_seeds(getattr(args, 'category_list', None))
    SHARD_DIR.mkdir(exist_ok=True)
    prefixes = []
    for cat, recs in seeds.items():
        prov = CATEGORY_PROVIDER[cat]
        shard = SHARD_DIR / f"mock_{cat}.jsonl"
        sample = _stratified_sample(recs, args.mock_limit)
        with open(shard, "w", encoding="utf-8") as f:
            for s in sample:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        prefix = f"v5_mock_{cat}_"
        prefixes.append((prov, prefix))
        r = subprocess.run(
            [PY, "-u", str(TEACHER / "run_v5_batch.py"), "--teacher", prov,
             "--tier", "primary", "--mock", "--seeds", str(shard),
             "--prefix", prefix, "--no-ntfy"],
            cwd=str(TEACHER))
        if r.returncode != 0:
            print(f"[mock] FAILED generating {cat} (exit {r.returncode})")
            return 1
        print(f"[mock] {cat}: {len(sample)} traces generated "
              f"(behaviors: {sorted({s['behavior'] for s in sample})})")

    graded_path = TEACHER / "graded_v5_mock.jsonl"
    graded = []
    for prov, prefix in prefixes:
        for rec in read_jsonl(TRACES / f"{prefix}{prov}.jsonl"):
            g = grade_v5.grade(rec, client=None)     # mechanical-only: zero API calls
            m = rec.get("meta", {})
            graded.append({"id": f"{prefix}{prov}:{m.get('task_id')}",
                           "trace_file": f"{prefix}{prov}.jsonl",
                           "task_id": m.get("task_id"), "category": m.get("category"),
                           "domain": m.get("domain"), "behavior": m.get("behavior"),
                           "teacher_provenance": m.get("teacher_provenance"), **g})
    with open(graded_path, "w", encoding="utf-8") as f:
        for g in graded:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")
    npass = sum(1 for g in graded if g["result"] == "PASS")
    print(f"\n[mock] graded {len(graded)} traces (mechanical-only): "
          f"{npass} PASS / {len(graded) - npass} FAIL -> {graded_path.name}")

    r = subprocess.run([PY, "-u", str(HERE / "bank_dataset_v5.py"), "--mock",
                        "--graded", str(graded_path)], cwd=str(HERE))
    if r.returncode != 0:
        print(f"[mock] BANKING FAILED (exit {r.returncode})")
        return 1

    print("\n[mock] SMOKE TEST GREEN - full pipeline (gen -> grade -> bank) "
          "ran end-to-end with zero real API calls.")
    print(f"[mock] output: data/train_v5_mock.jsonl, {graded_path.relative_to(HERE)}")
    return 0


# ============================================================== real run ====
def workers_for_provider(provider: str, args) -> int:
    """--workers-deepseek/--workers-minimax stay the explicit knobs for the
    two original providers; any OTHER provider a --provider-map override
    introduces (glm/kimi/qwen/...) uses --workers-per-provider."""
    if provider == "deepseek":
        return args.workers_deepseek
    if provider == "minimax":
        return args.workers_minimax
    return args.workers_per_provider


def make_shards(seeds: dict[str, list[dict]], args) -> list[tuple[str, str, Path]]:
    """Bucket every seed by its OWN routed provider (behavior-specific winner
    if the map named one, else the category provider), then shard each
    bucket. Generic over whatever providers routing currently yields — not
    hardcoded to deepseek/minimax — so a --provider-map assigning work to any
    candidate still gets workers spawned for it. (A provider that is silently
    unscheduled is a real bug: those seeds would simply never run.)"""
    SHARD_DIR.mkdir(exist_ok=True)
    buckets: dict[str, list[dict]] = defaultdict(list)
    for cat, recs in seeds.items():
        for s in recs:
            buckets[provider_for_seed(s)].append(s)

    out = []
    for provider in sorted(buckets):
        pool = interleave_pool(buckets[provider])
        n = max(1, workers_for_provider(provider, args))
        for i in range(n):
            f = SHARD_DIR / f"shard_{provider}{i + 1}.jsonl"
            # ALWAYS rewrite. Reusing an existing shard silently pins the run to
            # a previous invocation's routing/worker-count, which would make a
            # refill with a different --provider-map generate the wrong seeds.
            with open(f, "w", encoding="utf-8") as fh:
                for s in pool[i::n]:
                    fh.write(json.dumps(s, ensure_ascii=False) + "\n")
            out.append((provider, f"v5_{provider}{i + 1}_", f))
    return out


def interleave_pool(pool: list[dict]) -> list[dict]:
    """Round-robin a provider's seeds across (category, behavior) groups.

    Pools are otherwise built category-by-category with each category's seeds
    ordered action -> clarify -> honest_failure, and stride-sharding preserves
    that order — so ANY early stop truncates every worker at the same
    category/behavior boundary rather than thinning the set evenly. That is
    what turned the 2026-07-25 credit halt into 507/507 action in one category
    and 0% action in four others (V5_CONTAMINATION_DIAGNOSIS.md §2).

    Interleaving makes a partial run a proportional sample of the whole, so a
    truncated run is merely smaller instead of pathologically skewed.
    Deterministic: no RNG, groups ordered by key, so shards stay reproducible.
    """
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for s in pool:
        groups[(s.get("category"), s.get("behavior"))].append(s)
    ordered = [groups[k] for k in sorted(groups, key=lambda k: (str(k[0]), str(k[1])))]
    out: list[dict] = []
    for row in zip_longest(*ordered):
        out.extend(s for s in row if s is not None)
    return out


def routed_providers(seeds: dict[str, list[dict]]) -> list[str]:
    """Every provider that actually receives seeds under current routing."""
    return sorted({provider_for_seed(s) for recs in seeds.values() for s in recs})


def spawn(teacher: str, tier: str, prefix: str, shard: Path, budget: float
         ) -> subprocess.Popen:
    env = dict(os.environ, PYTHONIOENCODING="utf-8",
              TEACHER_SANDBOX_DIR=str(Path(os.environ.get("TEMP", "/tmp"))
                                      / f"jarvis_sbx_{prefix.rstrip('_')}"),
              TEACHER_TASK_TIMEOUT_S="360", TEACHER_BUDGET_USD=str(budget))
    log = SHARD_DIR / f"{prefix.rstrip('_')}.log"
    return subprocess.Popen(
        [PY, "-u", str(TEACHER / "run_v5_batch.py"), "--teacher", teacher,
         "--tier", tier, "--seeds", str(shard), "--prefix", prefix, "--no-ntfy"],
        cwd=str(TEACHER), env=env,
        stdout=open(log, "w", encoding="utf-8"), stderr=subprocess.STDOUT)


def scan_grades(prefixes: list[tuple[str, str]], grade_cache: dict, client
                ) -> dict:
    """Mechanically grade every new trace inline (cheap); LLM-judge new
    mechanical-passes concurrently so judging never becomes the bottleneck."""
    to_judge: list[tuple[str, dict, dict]] = []   # (cache_key, rec, mech_result)
    for teacher, prefix in prefixes:
        for rec in read_jsonl(TRACES / f"{prefix}{teacher}.jsonl"):
            m = rec.get("meta", {})
            key = f"{prefix}{teacher}:{m.get('task_id')}"
            if key in grade_cache:
                continue
            ok, reasons = grade_v5.mechanical_grade(rec)
            entry = {"id": key, "trace_file": f"{prefix}{teacher}.jsonl",
                     "task_id": m.get("task_id"), "category": m.get("category"),
                     "domain": m.get("domain"), "behavior": m.get("behavior"),
                     "teacher_provenance": m.get("teacher_provenance"),
                     "mechanical": "PASS" if ok else "FAIL",
                     "mechanical_reasons": reasons, "judge": None,
                     "judge_reason": None,
                     "result": "PASS" if ok else "FAIL"}
            grade_cache[key] = entry
            if ok and client is not None:
                to_judge.append((key, rec, entry))

    if to_judge:
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = {ex.submit(grade_v5.llm_judge, rec, client): key
                   for key, rec, _entry in to_judge}
            for fut in as_completed(futs):
                key = futs[fut]
                try:
                    jok, jreason = fut.result()
                except Exception as e:  # noqa: BLE001
                    jok, jreason = True, f"judge error, deferred to mechanical ({e})"
                grade_cache[key]["judge"] = "PASS" if jok else "FAIL"
                grade_cache[key]["judge_reason"] = jreason
                grade_cache[key]["result"] = "PASS" if jok else "FAIL"

    passed = [g for g in grade_cache.values() if g["result"] == "PASS"]
    spend = sum(m.get("cost_reported") or m.get("cost_usd") or 0.0
               for teacher, prefix in prefixes
               for m in (r["meta"] for r in read_jsonl(TRACES / f"{prefix}{teacher}.jsonl")))
    pass_by_cat = Counter(g["category"] for g in passed)
    return {"grade_cache": grade_cache, "spend": spend,
            "pass_by_cat": dict(pass_by_cat), "n_graded": len(grade_cache),
            "n_pass": len(passed)}


def write_checkpoint(state: dict) -> None:
    CHECKPOINT_PATH.write_text(json.dumps(state, indent=2, default=str),
                               encoding="utf-8")


def real_run(args) -> int:
    clear_stale_pause()
    key = harness.openrouter_key()
    if not key:
        print("no OPENROUTER_API_KEY - cannot run (set it in Jarvis/.env)")
        return 2
    judge_client = None if args.no_judge else v5_client.V5OpenRouterClient(key)

    t0 = time.time()
    seeds = load_all_seeds(getattr(args, 'category_list', None))
    total_seeds = sum(len(v) for v in seeds.values())
    shards = make_shards(seeds, args)
    prefixes = [(t, p) for t, p, _ in shards]

    providers = routed_providers(seeds)
    worker_summary = ", ".join(f"{workers_for_provider(p, args)} {p}" for p in providers)
    harness.notify("v5 dataset", f"START: {total_seeds} seeds, {worker_summary} "
                   "workers", tags="rocket")

    grade_cache: dict = {}
    credit_halted = False
    if not args.skip_main:
        procs = [spawn(t, "primary", p, f, round(args.cap / max(len(shards), 1), 2))
                 for t, p, f in shards]
        print(f"[gen] spawned {len(procs)} workers over {total_seeds} seeds")
        last_ckpt = last_ntfy_pass = 0
        last_progress_t = time.time()
        last_done_by_cat: dict = {}
        try:
            while any(pr.poll() is None for pr in procs):
                time.sleep(30)
                s = scan_grades(prefixes, grade_cache, judge_client)
                if s["n_graded"] != len(last_done_by_cat):
                    last_progress_t = time.time()
                    last_done_by_cat = dict(s["pass_by_cat"])
                elif time.time() - last_progress_t > STALL_ALERT_S:
                    harness.notify("v5 dataset STALL",
                                   f"no grading progress in {STALL_ALERT_S // 60} min "
                                   f"({s['n_graded']} graded so far)", tags="warning")
                    last_progress_t = time.time()   # don't spam every poll after
                for cat, target in PASS_TARGETS.items():
                    if s["pass_by_cat"].get(cat, 0) >= target and \
                            not last_done_by_cat.get(f"_notified_{cat}"):
                        harness.notify("v5 dataset", f"{cat} reached its "
                                       f"{target}-pass target", tags="checkered_flag")
                        last_done_by_cat[f"_notified_{cat}"] = True
                if s["n_pass"] - last_ntfy_pass >= 1000:
                    last_ntfy_pass = s["n_pass"] - (s["n_pass"] % 1000)
                    elapsed_min = (time.time() - t0) / 60
                    harness.notify("v5 dataset progress",
                                   f"{s['n_pass']} passes / {s['n_graded']} graded "
                                   f"· ${s['spend']:.2f} spent · {elapsed_min:.0f} min",
                                   "bar_chart")
                if s["n_graded"] - last_ckpt >= CHECKPOINT_EVERY:
                    last_ckpt = s["n_graded"]
                    write_checkpoint({"phase": "main", "n_graded": s["n_graded"],
                                     "n_pass": s["n_pass"], "spend": s["spend"],
                                     "elapsed_min": (time.time() - t0) / 60})
                if s["spend"] > args.cap:
                    config.PAUSE_SENTINEL.touch()
                    harness.notify("v5 dataset ABORT",
                                   f"spend ${s['spend']:.2f} exceeded cap ${args.cap} "
                                   "- PAUSE dropped", "rotating_light")
                    break
        except KeyboardInterrupt:
            print("\n[gen] Ctrl+C - touching PAUSE, waiting for in-flight tasks "
                  "to finish (give it a minute)...")
            config.PAUSE_SENTINEL.touch()
            harness.notify("v5 dataset PAUSED", "operator interrupt - finishing "
                           "in-flight tasks then stopping", "double_vertical_bar")
            for pr in procs:
                pr.wait(timeout=180)
            write_checkpoint({"phase": "paused", "elapsed_min": (time.time() - t0) / 60})
            return 0
        for pr in procs:
            pr.wait(timeout=600)
        if config.PAUSE_SENTINEL.exists():
            config.PAUSE_SENTINEL.unlink()
        # A worker that died on credit/auth exits EXIT_CREDIT_HALT, not 0. Without
        # this the orchestrator cannot distinguish "every shard finished" from
        # "every shard ran out of money", and would bank a fractional run and
        # stamp it phase=done — which is exactly what happened on 2026-07-25 at
        # 23% coverage (V5_CONTAMINATION_DIAGNOSIS.md §7).
        halted = [p for pr, (_t, p, _f) in zip(procs, shards)
                  if pr.returncode == EXIT_CREDIT_HALT]
        if halted:
            credit_halted = True
            print(f"[gen] CREDIT/AUTH HALT: {len(halted)}/{len(procs)} workers "
                  "stopped for lack of OpenRouter credit")

    s = scan_grades(prefixes, grade_cache, judge_client)
    print(f"[gen] main legs: {s['n_graded']} graded, {s['n_pass']} PASS, "
          f"${s['spend']:.2f}")

    # --- optional bounded retry over failures, on the SAME provider ---------
    # Seed pools are finite, so at single-shot rates some categories only reach
    # their floor with a second attempt. Strictly capped at ONE retry per seed
    # (a fresh prefix, so a seed can never be retried twice), and skipped
    # entirely if the run already died on credit.
    if args.retry_failures and not credit_halted:
        retry_by_provider: dict[str, list[dict]] = defaultdict(list)
        seeds_by_id_r = {s2["id"]: s2 for cat in seeds.values() for s2 in cat}
        for g in [x for x in grade_cache.values() if x["result"] == "FAIL"]:
            seed = seeds_by_id_r.get(g["task_id"])
            if seed:
                retry_by_provider[provider_for_seed(seed)].append(seed)
        retry_prefixes = []
        for prov, todo in retry_by_provider.items():
            if not todo:
                continue
            shard = SHARD_DIR / f"retry_{prov}.jsonl"
            with open(shard, "w", encoding="utf-8") as f:
                for s2 in todo:
                    f.write(json.dumps(s2, ensure_ascii=False) + "\n")
            prefix = f"v5_retry_{prov}_"
            retry_prefixes.append((prov, prefix))
            print(f"[gen] retry-failures: {len(todo)} seeds -> {prov}")
            subprocess.run([PY, "-u", str(TEACHER / "run_v5_batch.py"),
                            "--teacher", prov, "--tier", "primary",
                            "--seeds", str(shard), "--prefix", prefix,
                            "--no-ntfy"], cwd=str(TEACHER))
        if retry_prefixes:
            prefixes = prefixes + retry_prefixes
            s = scan_grades(retry_prefixes, grade_cache, judge_client)
            print(f"[gen] after retry pass: {s['n_pass']} total PASS")

    # --- cross_primary retry: seeds whose PRIMARY attempt failed ------------
    fails = [g for g in grade_cache.values() if g["result"] == "FAIL"]
    seeds_by_id = {s2["id"]: s2 for cat in seeds.values() for s2 in cat}
    by_other_provider: dict[str, list[dict]] = defaultdict(list)
    for g in fails:
        seed = seeds_by_id.get(g["task_id"])
        if not seed:
            continue
        prov = other_primary(provider_for_seed(seed))
        by_other_provider[prov].append(seed)

    cross_prefixes = []
    for prov, todo in by_other_provider.items():
        if not todo:
            continue
        shard = SHARD_DIR / f"cross_{prov}.jsonl"
        with open(shard, "w", encoding="utf-8") as f:
            for s2 in todo:
                f.write(json.dumps(s2, ensure_ascii=False) + "\n")
        prefix = f"v5_cross_{prov}_"
        cross_prefixes.append((prov, prefix))
        subprocess.run([PY, "-u", str(TEACHER / "run_v5_batch.py"), "--teacher", prov,
                        "--tier", "cross_primary", "--seeds", str(shard),
                        "--prefix", prefix, "--no-ntfy"], cwd=str(TEACHER))
    if cross_prefixes:
        s2 = scan_grades(cross_prefixes, grade_cache, judge_client)
        print(f"[gen] cross_primary retry: {len(fails)} retried, "
              f"+{s2['n_pass'] - s['n_pass']} newly PASS")

    # --- opus rescue: still-failing seeds, hard budget cap -------------------
    still_fail = [g for g in grade_cache.values() if g["result"] == "FAIL"]
    total_spend_so_far = scan_grades(prefixes + cross_prefixes, grade_cache,
                                     None)["spend"]
    opus_budget = max(0.0, min(OPUS_CAP_USD, args.cap - total_spend_so_far))
    est_per_opus = 0.05
    n_afford = int(opus_budget / est_per_opus)
    rescue_seeds = [seeds_by_id[g["task_id"]] for g in still_fail
                   if g["task_id"] in seeds_by_id][:n_afford]
    if rescue_seeds:
        if opus_budget >= OPUS_WARN_USD:
            harness.notify("v5 dataset", f"opus rescue budget at "
                           f"${opus_budget:.2f} (warn threshold ${OPUS_WARN_USD})",
                           tags="warning")
        shard = SHARD_DIR / "opus_rescue.jsonl"
        with open(shard, "w", encoding="utf-8") as f:
            for s2 in rescue_seeds:
                f.write(json.dumps(s2, ensure_ascii=False) + "\n")
        prefix = "v5_opusfb_"
        env = dict(os.environ, PYTHONIOENCODING="utf-8",
                  TEACHER_SANDBOX_DIR=str(Path(os.environ.get("TEMP", "/tmp"))
                                          / "jarvis_sbx_opusfb"),
                  TEACHER_TASK_TIMEOUT_S="360", TEACHER_BUDGET_USD=str(opus_budget))
        subprocess.run([PY, "-u", str(TEACHER / "run_v5_batch.py"), "--teacher", "opus",
                        "--tier", "opus_rescue", "--seeds", str(shard),
                        "--prefix", prefix, "--no-ntfy"],
                       cwd=str(TEACHER), env=env)
        s3 = scan_grades([("opus", prefix)], grade_cache, judge_client)
        print(f"[gen] opus rescue: {len(rescue_seeds)}/{len(still_fail)} attempted "
              f"(budget ${opus_budget:.2f}), now {s3['n_pass']} total PASS")

    with open(GRADED_OUT, "w", encoding="utf-8") as f:
        for g in grade_cache.values():
            f.write(json.dumps(g, ensure_ascii=False) + "\n")

    # --- banking + report -----------------------------------------------------
    r = subprocess.run([PY, "-u", str(HERE / "bank_dataset_v5.py")], cwd=str(HERE))
    banked_ok = r.returncode == 0

    final = scan_grades(prefixes + cross_prefixes +
                        ([("opus", "v5_opusfb_")] if rescue_seeds else []),
                        grade_cache, None)
    write_report(final, seeds, total_seeds, time.time() - t0, args)

    attempted = len(grade_cache)
    coverage = attempted / max(total_seeds, 1)
    # `done` is a promise the gate relies on. Only make it when the run really
    # finished: no worker died on credit, and the seed pool was actually worked
    # through. Otherwise say `halted` and let gate item 1 stop training.
    if credit_halted:
        phase, reason = "halted", ("workers ran out of OpenRouter credit "
                                   "(HTTP 402); add credit and re-run to resume")
    elif coverage < 0.95:
        phase, reason = "halted", (f"only {attempted}/{total_seeds} seeds "
                                   f"({100 * coverage:.0f}%) were attempted")
    else:
        phase, reason = "done", ""
    write_checkpoint({"phase": phase, "reason": reason,
                      "n_pass": final["n_pass"], "spend": final["spend"],
                      "attempted": attempted, "total_seeds": total_seeds,
                      "coverage": round(coverage, 4),
                      "elapsed_min": (time.time() - t0) / 60})

    if phase == "halted":
        print(f"[gen] RUN HALTED - {reason}")
        harness.notify("v5 dataset HALTED",
                       f"{reason}. {final['n_pass']} passes banked from "
                       f"{100 * coverage:.0f}% coverage - NOT a complete run, "
                       "training will not start", "rotating_light")
        return 1
    harness.notify("v5 dataset generation DONE",
                   f"{final['n_pass']} passed traces · ${final['spend']:.2f} total "
                   f"· {(time.time() - t0) / 60:.0f} min · banked={banked_ok}",
                   "white_check_mark")
    return 0 if banked_ok else 1


def write_report(final: dict, seeds: dict, total_seeds: int, elapsed_s: float,
                 args) -> None:
    manifest_path = HERE / "data" / "train_v5_big.manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) \
        if manifest_path.exists() else {}
    teacher_stats: dict = {}
    for g in final["grade_cache"].values():
        prov = (g.get("teacher_provenance") or {}).get("model", "?")
        tier = (g.get("teacher_provenance") or {}).get("tier", "?")
        key = f"{prov}/{tier}"
        d = teacher_stats.setdefault(key, {"n": 0, "pass": 0})
        d["n"] += 1
        d["pass"] += g["result"] == "PASS"

    lines = [
        "# DATASET_V5_REPORT.md\n",
        f"Generated {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}.\n",
        "## Seed / pass matrix\n",
        "| category | seeds | pass target | passes |",
        "|---|---|---|---|",
    ]
    for cat, recs in seeds.items():
        npass = final["pass_by_cat"].get(cat, 0)
        lines.append(f"| {cat} | {len(recs)} | {PASS_TARGETS[cat]} | {npass} |")
    lines.append(f"\n**Total seeds:** {total_seeds} · **Total passes:** "
                 f"{final['n_pass']} ({100 * final['n_pass'] / max(total_seeds, 1):.1f}%)\n")

    lines.append("## Per-teacher pass rates + spend\n")
    lines.append("| model / tier | attempted | pass | rate |")
    lines.append("|---|---|---|---|")
    for key, d in sorted(teacher_stats.items()):
        rate = 100 * d["pass"] / max(d["n"], 1)
        lines.append(f"| {key} | {d['n']} | {d['pass']} | {rate:.0f}% |")
    lines.append(f"\n**Total spend:** ${final['spend']:.2f} (opus rescue capped at "
                 f"${OPUS_CAP_USD}, warned at ${OPUS_WARN_USD})\n")

    lines.append("## Concurrency + wall-clock\n")
    providers = routed_providers(seeds)
    plan = ", ".join(f"{p} x{workers_for_provider(p, args)}" for p in providers)
    lines.append(f"- workers: {plan} (simultaneous)")
    lines.append(f"- elapsed: {elapsed_s / 60:.1f} min\n")

    guard_stats_path = TEACHER / "v5_seeds_guard_stats.json"
    if guard_stats_path.exists():
        gs = json.loads(guard_stats_path.read_text(encoding="utf-8"))
        lines.append("## Seed-generation guard stats\n")
        lines.append(f"- holdout-guard drops: {gs.get('dropped_guard')}")
        lines.append(f"- internal-dup drops: {gs.get('dropped_internal')}\n")

    if manifest:
        lines.append("## Banked dataset\n")
        lines.append(f"- {manifest.get('dataset')}: {manifest.get('n_total')} examples "
                     f"({manifest.get('n_v5_new')} new v5, "
                     f"{manifest.get('n_v4_folded')} v4-folded)")
        lines.append("- sha256:")
        for name, h in (manifest.get("sha256") or {}).items():
            lines.append(f"  - `{name}`: `{h}`")
        lines.append("")

    lines.append("---\n**DATA READY — training queue is a separate dispatch.**\n")
    (HERE / "DATASET_V5_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"[report] wrote {HERE / 'DATASET_V5_REPORT.md'}")


def parse_provider_map(raw: dict) -> tuple[dict, dict]:
    """Accept BOTH shapes and normalize:

      flat   {"screen_grounded": "glm"}
      nested {"screen_grounded": {"_category": "glm", "action": "kimi"}}

    Returns (category_overrides, behavior_overrides) where behavior_overrides
    is {(category, behavior): provider}. Nested is what run_bakeoff.py now
    emits (a model can ace one behavior and flub another in the same
    category); flat stays supported so older maps keep working.
    """
    cat_over: dict[str, str] = {}
    beh_over: dict[tuple[str, str], str] = {}
    for cat, val in raw.items():
        if isinstance(val, str):
            cat_over[cat] = val
        elif isinstance(val, dict):
            if "_category" in val:
                cat_over[cat] = val["_category"]
            for beh, prov in val.items():
                if beh != "_category":
                    beh_over[(cat, beh)] = prov
        else:
            raise SystemExit(f"--provider-map: {cat!r} must map to a provider "
                             f"string or an object, got {type(val).__name__}")
    return cat_over, beh_over


def apply_provider_map(path: str) -> None:
    """Override provider routing at runtime from a bake-off winners file.
    Merges over the in-code defaults rather than replacing them — a category
    the map doesn't mention keeps its default provider — and the in-code
    CATEGORY_PROVIDER literal is never edited; this is strictly a runtime
    override the operator opts into per invocation."""
    global CATEGORY_PROVIDER, BEHAVIOR_PROVIDER
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"--provider-map {path}: file not found")
    raw = json.loads(p.read_text(encoding="utf-8"))
    cat_over, beh_over = parse_provider_map(raw)

    unknown_cats = (set(cat_over) | {c for c, _b in beh_over}) - set(CATEGORY_PROVIDER)
    if unknown_cats:
        raise SystemExit(f"--provider-map {path}: unknown categories {unknown_cats}")
    unknown_providers = (set(cat_over.values()) | set(beh_over.values())) \
        - set(config.MODELS)
    if unknown_providers:
        raise SystemExit(f"--provider-map {path}: unknown provider(s) "
                         f"{unknown_providers} (not in config.MODELS)")
    unknown_beh = {b for _c, b in beh_over} - {"action", "clarify", "honest_failure"}
    if unknown_beh:
        raise SystemExit(f"--provider-map {path}: unknown behavior(s) {unknown_beh}")

    CATEGORY_PROVIDER = {**CATEGORY_PROVIDER, **cat_over}
    BEHAVIOR_PROVIDER = {**BEHAVIOR_PROVIDER, **beh_over}
    print(f"[provider-map] applied {path}")
    print(f"[provider-map] category routing : {CATEGORY_PROVIDER}")
    if BEHAVIOR_PROVIDER:
        pretty = {f"{c}/{b}": v for (c, b), v in sorted(BEHAVIOR_PROVIDER.items())}
        print(f"[provider-map] behavior routing : {pretty}")


def provider_for_seed(seed: dict) -> str:
    """Route ONE seed: behavior-specific winner if the map named one for this
    (category, behavior), else the category-level provider."""
    cat = seed.get("category")
    beh = seed.get("behavior")
    return BEHAVIOR_PROVIDER.get((cat, beh)) or CATEGORY_PROVIDER[cat]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mock-teacher", action="store_true")
    ap.add_argument("--mock-limit", type=int, default=5)
    ap.add_argument("--workers-deepseek", type=int, default=10)
    ap.add_argument("--workers-minimax", type=int, default=10)
    ap.add_argument("--workers-per-provider", type=int, default=10,
                    help="worker count for any provider introduced via "
                    "--provider-map that isn't deepseek/minimax")
    ap.add_argument("--provider-map", default=None,
                    help="path to a {category: provider} JSON (e.g. "
                    "teacher/bakeoff_provider_map.json) overriding the default "
                    "CATEGORY_PROVIDER assignment for this run only")
    ap.add_argument("--cap", type=float, default=90.0,
                    help="total $ ceiling for the main legs + retries (opus "
                    "rescue has its own separate cap)")
    ap.add_argument("--skip-main", action="store_true",
                    help="jump straight to grading + fallback tiers + banking")
    ap.add_argument("--no-judge", action="store_true",
                    help="mechanical-only grading (no LLM verifier calls)")
    ap.add_argument("--categories", default=None,
                    help="comma-separated subset of categories to run "
                    "(default: all six)")
    ap.add_argument("--retry-failures", action="store_true",
                    help="after the main legs, make ONE more attempt per "
                    "graded-FAIL seed on the same provider (hard cap: 1 retry "
                    "per seed). Seed pools are finite; some categories only "
                    "reach their floor with a second attempt.")
    args = ap.parse_args()

    args.category_list = parse_categories(args.categories)
    if args.category_list:
        print(f"[categories] restricted to: {', '.join(args.category_list)}")
    if args.provider_map:
        apply_provider_map(args.provider_map)

    if args.dry_run:
        return dry_run(args)
    if args.mock_teacher:
        return mock_run(args)
    return real_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
