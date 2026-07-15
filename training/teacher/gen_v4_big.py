"""v4-BIG parallel generation orchestrator.

- Splits seeds_v4_big.jsonl by teacher (minimax=clarify; deepseek=action+hf)
  into 10 deterministic shards (7 deepseek / 3 minimax), one worker process
  per shard, each running the PROVEN run_batch.py loop with an ISOLATED
  sandbox (TEACHER_SANDBOX_DIR), 6-min per-task timeout, --no-ntfy.
- Monitors progress + traces; grades incrementally with grader v2; ntfy every
  300 completed traces with done/total, pass rate, spend, ETA.
- BUDGET: aborts (touches the PAUSE sentinel) if projected total spend exceeds
  the cap. After the main legs, runs the Opus fallback: ONE retry per graded-
  FAIL seed (priority clarify > honest_failure > action), budget-capped.
- Resumable: shard files are written once; per-shard progress files make
  re-runs skip completed ids. PAUSE sentinel stops all workers cleanly.

Outputs: graded_v4big.jsonl (all shards + fallback), gen_v4big_summary.json.

  python gen_v4_big.py            # full run
  python gen_v4_big.py --workers 10 --cap 12 --opus-cap 5
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import config  # noqa: E402
import grade_tier0  # noqa: E402
import harness  # noqa: E402

SEEDS = HERE / "seeds_v4_big.jsonl"
SHARD_DIR = HERE / "shards_v4big"
GRADED_OUT = HERE / "graded_v4big.jsonl"
SUMMARY = HERE / "gen_v4big_summary.json"
PY = sys.executable
TRACES = config.TRACES_DIR


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip()]


def make_shards(n_deep: int, n_mini: int) -> list[tuple[str, str, Path]]:
    """[(teacher, prefix, shard_file)] — deterministic stride split, reused on resume."""
    SHARD_DIR.mkdir(exist_ok=True)
    seeds = read_jsonl(SEEDS)
    deep = [s for s in seeds if s["category"] != "clarify"]
    mini = [s for s in seeds if s["category"] == "clarify"]
    out = []
    for name, pool, n in (("d", deep, n_deep), ("m", mini, n_mini)):
        teacher = "deepseek" if name == "d" else "minimax"
        for i in range(n):
            f = SHARD_DIR / f"shard_{name}{i + 1}.jsonl"
            if not f.exists():                       # resume: keep old shards
                with open(f, "w", encoding="utf-8") as fh:
                    for s in pool[i::n]:
                        fh.write(json.dumps(s, ensure_ascii=False) + "\n")
            out.append((teacher, f"v4big_{name}{i + 1}_", f))
    return out


def spawn(teacher: str, prefix: str, shard: Path, budget: float) -> subprocess.Popen:
    env = dict(os.environ,
               PYTHONIOENCODING="utf-8",
               TEACHER_SANDBOX_DIR=str(Path(os.environ.get("TEMP", "/tmp"))
                                       / f"jarvis_sbx_{prefix.rstrip('_')}"),
               TEACHER_TASK_TIMEOUT_S="360",
               TEACHER_BUDGET_USD=str(budget))
    log = SHARD_DIR / f"{prefix.rstrip('_')}.log"
    return subprocess.Popen(
        [PY, "-u", str(HERE / "run_batch.py"), "--teacher", teacher,
         "--seeds", str(shard), "--prefix", prefix, "--no-ntfy"],
        cwd=str(HERE), env=env,
        stdout=open(log, "w", encoding="utf-8"),
        stderr=subprocess.STDOUT)


def scan(prefixes: list[tuple[str, str]]) -> dict:
    """Aggregate: traces done, spend, grades per (category)."""
    done = spend = 0
    grades: dict = {}
    pass_by_cat: Counter = Counter()
    all_by_cat: Counter = Counter()
    for teacher, prefix in prefixes:
        for rec in read_jsonl(TRACES / f"{prefix}{teacher}.jsonl"):
            m = rec["meta"]
            done += 1
            spend += m.get("cost_reported") or m.get("cost_usd") or 0.0
            key = f"{prefix}{m['task_id']}"
            if key not in grades:
                ok, reasons = grade_tier0.grade_v2(rec)
                grades[key] = {"task_id": m["task_id"], "teacher": teacher,
                               "prefix": prefix, "result": "PASS" if ok else "FAIL",
                               "reasons": reasons,
                               "category": m.get("category") or m.get("expected_outcome"),
                               "domain": m.get("domain")}
            cat = grades[key]["category"] or "action"
            all_by_cat[cat] += 1
            if grades[key]["result"] == "PASS":
                pass_by_cat[cat] += 1
    return {"done": done, "spend": spend, "grades": grades,
            "pass_by_cat": dict(pass_by_cat), "all_by_cat": dict(all_by_cat)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers-deepseek", type=int, default=7)
    ap.add_argument("--workers-minimax", type=int, default=3)
    ap.add_argument("--cap", type=float, default=12.0,
                    help="total $ ceiling for this run (main + fallback)")
    ap.add_argument("--opus-cap", type=float, default=5.0)
    ap.add_argument("--skip-main", action="store_true",
                    help="jump straight to grading + opus fallback")
    args = ap.parse_args()

    t0 = time.time()
    total_seeds = len(read_jsonl(SEEDS))
    shards = make_shards(args.workers_deepseek, args.workers_minimax)
    prefixes = [(t, p) for t, p, _ in shards]

    if not args.skip_main:
        per_worker_budget = round(args.cap / len(shards), 2)
        procs = [spawn(t, p, f, per_worker_budget) for t, p, f in shards]
        print(f"[gen] spawned {len(procs)} workers over {total_seeds} seeds")
        last_ntfy_mark = 0
        while any(pr.poll() is None for pr in procs):
            time.sleep(30)
            s = scan(prefixes)
            rate = s["done"] / max(time.time() - t0, 1)
            eta_min = (total_seeds - s["done"]) / max(rate, 0.01) / 60
            print(f"[gen] {s['done']}/{total_seeds} ${s['spend']:.2f} "
                  f"eta {eta_min:.0f}m", flush=True)
            if s["spend"] > args.cap:
                config.PAUSE_SENTINEL.touch()
                harness.notify("v4-big ABORT",
                               f"spend ${s['spend']:.2f} exceeded cap "
                               f"${args.cap} — PAUSE dropped", "rotating_light")
                break
            if s["done"] - last_ntfy_mark >= 300:
                last_ntfy_mark = s["done"] - (s["done"] % 300)
                npass = sum(s["pass_by_cat"].values())
                harness.notify(
                    "v4-big progress",
                    f"{s['done']}/{total_seeds} traces · pass "
                    f"{100 * npass / max(s['done'], 1):.0f}% · "
                    f"${s['spend']:.2f} spent · ~{eta_min:.0f} min left",
                    "bar_chart")
        for pr in procs:
            pr.wait(timeout=600)

    # final grade of the main legs
    s = scan(prefixes)
    fails = [g for g in s["grades"].values() if g["result"] == "FAIL"]
    print(f"[gen] main legs: {s['done']} traces, "
          f"{s['done'] - len(fails)} PASS, {len(fails)} FAIL, ${s['spend']:.2f}")

    # --- Opus fallback: ONE retry per failed seed, priority c > hf > action ----
    seeds_by_id = {x["id"]: x for x in read_jsonl(SEEDS)}
    prio = {"clarify": 0, "honest_failure": 1, "action": 2}
    retry = sorted((seeds_by_id[g["task_id"]] for g in fails
                    if g["task_id"] in seeds_by_id),
                   key=lambda x: prio.get(x["category"], 3))
    opus_budget = min(args.opus_cap, max(args.cap - s["spend"], 0))
    est_per = 0.033                                   # bake-off measured
    n_afford = int(opus_budget / est_per)
    trimmed = retry[:n_afford]
    fb_file = HERE / "seeds_v4big_opusfb.jsonl"
    with open(fb_file, "w", encoding="utf-8") as f:
        for x in trimmed:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(f"[gen] opus fallback: {len(trimmed)}/{len(fails)} fails retried "
          f"(budget ${opus_budget:.2f})")
    if trimmed:
        env = dict(os.environ, PYTHONIOENCODING="utf-8",
                   TEACHER_SANDBOX_DIR=str(Path(os.environ.get("TEMP", "/tmp"))
                                           / "jarvis_sbx_opusfb"),
                   TEACHER_TASK_TIMEOUT_S="360",
                   TEACHER_BUDGET_USD=str(opus_budget))
        subprocess.run([PY, "-u", str(HERE / "run_batch.py"), "--teacher", "opus",
                        "--seeds", str(fb_file), "--prefix", "v4big_opusfb_",
                        "--no-ntfy"],
                       cwd=str(HERE), env=env,
                       stdout=open(SHARD_DIR / "opusfb.log", "w",
                                   encoding="utf-8"),
                       stderr=subprocess.STDOUT)

    # combined grading output (fallback rows tagged opus-fallback)
    all_grades = list(s["grades"].values())
    fb_spend = 0.0
    fb_pass = 0
    for rec in read_jsonl(TRACES / "v4big_opusfb_opus.jsonl"):
        m = rec["meta"]
        ok, reasons = grade_tier0.grade_v2(rec)
        fb_spend += m.get("cost_reported") or m.get("cost_usd") or 0.0
        fb_pass += ok
        all_grades.append({"task_id": m["task_id"], "teacher": "opus-fallback",
                           "prefix": "v4big_opusfb_",
                           "result": "PASS" if ok else "FAIL", "reasons": reasons,
                           "category": m.get("category"), "domain": m.get("domain")})
    with open(GRADED_OUT, "w", encoding="utf-8") as f:
        for g in all_grades:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")

    elapsed = (time.time() - t0) / 60
    passed = Counter()
    for g in all_grades:
        if g["result"] == "PASS":
            passed[(g["category"] or "action", g["domain"] or "?")] += 1
    total_pass = sum(passed.values())
    summary = {"seeds": total_seeds, "main_spend": round(s["spend"], 3),
               "opus_fallback": {"retried": len(trimmed), "passed": fb_pass,
                                 "spend": round(fb_spend, 3)},
               "total_spend": round(s["spend"] + fb_spend, 3),
               "total_pass": total_pass,
               "pass_matrix": {f"{c}/{d}": n for (c, d), n in sorted(passed.items())},
               "elapsed_min": round(elapsed, 1)}
    SUMMARY.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    harness.notify("v4-big generation DONE",
                   f"{total_pass} passed traces · ${summary['total_spend']:.2f} "
                   f"total · {elapsed:.0f} min elapsed · banking next",
                   "white_check_mark")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
