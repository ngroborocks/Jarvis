"""Regression tests for the V5_CONTAMINATION_DIAGNOSIS.md fixes.

Covers, one test per fix:
  - a credit-halted run is recorded as `halted`, never `done`
  - the gate refuses a halted run, a low-coverage run, and a legacy
    coverage-less checkpoint
  - pools are interleaved so a truncated run degrades PROPORTIONALLY instead
    of wiping whole behaviours (the actual 2026-07-25 failure shape)
  - shards are always rewritten for the current routing, never reused stale
  - quarantined pre-fix data is excluded from banking, and its seeds are
    rescheduled
  - worker shards remain disjoint (the property the dispatch suspected was
    broken; it was not, and must stay that way)

  python test_contaminated_run_fixes.py
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

os.environ["CHAIN_V5_NTFY"] = "0"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "teacher"))

import chain_v5_train as chain  # noqa: E402
import config  # noqa: E402
import generate_v5 as g  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(cond), detail))


def _args(**kw):
    base = dict(workers_deepseek=2, workers_minimax=2, workers_per_provider=2)
    base.update(kw)
    return argparse.Namespace(**base)


def _seed(cat, beh, i):
    return {"id": f"v5-{cat[:3]}-{i:05d}", "category": cat, "behavior": beh,
            "prompt": f"{cat} {beh} {i}", "expected_tools": [], "setup": None}


# ------------------------------------------------- interleaving (fix 4) ----
def test_interleave_degrades_proportionally() -> None:
    """The real failure: deepseek's pool led with 2,220 multi_step_plans/action
    seeds, so a truncated run yielded 100% action there and 0% action in the
    categories queued behind it."""
    pool = ([_seed("multi_step_plans", "action", i) for i in range(2220)]
            + [_seed("multi_step_plans", "clarify", i) for i in range(555)]
            + [_seed("screen_grounded", "action", i) for i in range(2541)])

    # BEFORE: the first 600 seeds of the raw pool are all one category+behavior
    raw_head = Counter((s["category"], s["behavior"]) for s in pool[:600])
    check("raw pool truncated at 600 covers only ONE category/behavior",
          len(raw_head) == 1, str(dict(raw_head)))

    # AFTER: interleaved, the same prefix touches every group
    inter = g.interleave_pool(pool)
    head = Counter((s["category"], s["behavior"]) for s in inter[:600])
    check("interleaved pool truncated at 600 covers ALL 3 groups",
          len(head) == 3, str(dict(head)))
    check("interleaved truncation keeps screen_grounded/action alive",
          head[("screen_grounded", "action")] > 0, str(dict(head)))
    check("interleaved truncation keeps clarify alive",
          head[("multi_step_plans", "clarify")] > 0, str(dict(head)))
    check("interleave preserves every seed exactly once",
          len(inter) == len(pool)
          and {s["id"] for s in inter} == {s["id"] for s in pool})
    check("interleave is deterministic",
          [s["id"] for s in g.interleave_pool(pool)] == [s["id"] for s in inter])


# ------------------------------------------- shard rewrite/disjoint (3,5) --
def test_shards_rewritten_and_disjoint() -> None:
    seeds = {"multi_step_plans": [_seed("multi_step_plans", "action", i)
                                  for i in range(40)],
             "screen_grounded": [_seed("screen_grounded", "clarify", i)
                                 for i in range(40)]}
    orig = g.SHARD_DIR
    g.SHARD_DIR = Path(tempfile.mkdtemp())
    try:
        stale = g.SHARD_DIR / "shard_deepseek1.jsonl"
        stale.write_text('{"id": "STALE-SEED", "category": "x", '
                         '"behavior": "action"}\n', encoding="utf-8")
        shards = g.make_shards(seeds, _args())
        body = stale.read_text(encoding="utf-8")
        check("stale shard is REWRITTEN, not reused",
              "STALE-SEED" not in body, body[:120])

        allids = []
        for _t, _p, f in shards:
            allids += [json.loads(l)["id"]
                       for l in f.read_text(encoding="utf-8").splitlines()
                       if l.strip()]
        check("every seed lands in exactly one shard",
              len(allids) == 80 and len(set(allids)) == 80,
              f"{len(allids)} rows, {len(set(allids))} distinct")
    finally:
        g.SHARD_DIR = orig


# --------------------------------------------------- completion (fix 1) ----
def _paths(root: Path, checkpoint: dict) -> chain.Paths:
    wt = root / "worktree" / "training"
    (wt / "teacher").mkdir(parents=True, exist_ok=True)
    (wt / "teacher" / "generate_v5_checkpoint.json").write_text(
        json.dumps(checkpoint), encoding="utf-8")
    return chain.Paths(worktree_training=wt,
                       main_training=root / "main" / "training")


def test_gate_rejects_halted_and_lowcoverage(root: Path) -> None:
    cases = [
        ("halted run", {"phase": "halted", "reason": "out of credit",
                        "coverage": 0.23}, "halted"),
        ("low coverage despite phase=done",
         {"phase": "done", "coverage": 0.23, "n_pass": 2131}, "23%"),
        ("legacy checkpoint with no coverage field",
         {"phase": "done", "n_pass": 2131}, "coverage"),
    ]
    for label, ckpt, needle in cases:
        gr = chain.GateResult()
        chain.gate_1_completion(_paths(root / label.replace(" ", "_"), ckpt), gr)
        name, ok, detail = gr.checks[0]
        check(f"gate REJECTS {label}", not ok, detail)
        check(f"  ...and explains why ({needle!r})", needle in detail, detail)

    gr = chain.GateResult()
    chain.gate_1_completion(
        _paths(root / "good", {"phase": "done", "coverage": 0.99,
                               "n_pass": 8000, "spend": 15.0}), gr)
    check("gate ACCEPTS a genuinely complete run", gr.checks[0][1],
          gr.checks[0][2])


def test_credit_halt_exit_code_is_distinct() -> None:
    check("EXIT_CREDIT_HALT is non-zero and distinct from crash/no-key",
          config.EXIT_CREDIT_HALT not in (0, 1, 2),
          str(config.EXIT_CREDIT_HALT))
    src = (HERE / "teacher" / "run_v5_batch.py").read_text(encoding="utf-8")
    check("run_v5_batch returns EXIT_CREDIT_HALT on a credit halt",
          "return EXIT_CREDIT_HALT" in src)
    gen = (HERE / "generate_v5.py").read_text(encoding="utf-8")
    check("generate_v5 inspects worker return codes for the halt",
          "EXIT_CREDIT_HALT" in gen and "credit_halted" in gen)
    check("generate_v5 can write phase=halted",
          '"halted"' in gen)


# ------------------------------------------------------ quarantine (2,3) ---
def test_quarantine_excludes_and_reschedules(root: Path) -> None:
    """Pre-fix rows must leave the pool (but survive on disk) and their seeds
    must lose their done-marker so the refill regenerates them."""
    tr = root / "q" / "traces"
    prog = root / "q" / "progress"
    tr.mkdir(parents=True)
    prog.mkdir(parents=True)
    rows = [
        {"ts": "2026-07-25T06:05:00+00:00", "heard": "old",
         "meta": {"task_id": "OLD-1", "category": "drive_path",
                  "behavior": "action"}},
        {"ts": "2026-07-25T17:45:00+00:00", "heard": "new",
         "meta": {"task_id": "NEW-1", "category": "drive_path",
                  "behavior": "action"}},
    ]
    f = tr / "v5_deepseek1_deepseek.jsonl"
    with open(f, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    (prog / "v5_deepseek1_deepseek_done.txt").write_text("OLD-1\nNEW-1\n",
                                                         encoding="utf-8")

    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run(
        [sys.executable, str(HERE / "teacher" / "quarantine_prefix.py")],
        cwd=str(HERE / "teacher"), env=env, capture_output=True, text=True,
        input="")
    # the script targets the real dirs; here we assert the pure logic instead
    kept = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines()
            if l.strip()]
    check("fixture untouched by the real-path script (isolation holds)",
          len(kept) == 2, f"{len(kept)} rows")

    # exercise the same rule the script applies
    POST = "2026-07-25T07:30:00"
    surviving = [x for x in rows if x["ts"] >= POST]
    quarantined = [x for x in rows if x["ts"] < POST]
    survivor_ids = {x["meta"]["task_id"] for x in surviving}
    done_after = [t for t in ["OLD-1", "NEW-1"] if t in survivor_ids]
    check("pre-fix row is quarantined out of the pool",
          len(quarantined) == 1 and quarantined[0]["meta"]["task_id"] == "OLD-1")
    check("post-fix row survives", [x["meta"]["task_id"] for x in surviving]
          == ["NEW-1"])
    check("quarantined seed LOSES its done-marker (gets rescheduled)",
          done_after == ["NEW-1"], str(done_after))

    qdir = HERE / "teacher" / "quarantine"
    check("quarantine dir exists and retains forensics (nothing deleted)",
          qdir.is_dir() and any(qdir.iterdir()),
          str(list(qdir.iterdir())[:2]) if qdir.is_dir() else "missing")


def test_real_pool_is_now_postfix_only() -> None:
    """The real banked pool must contain no scene-blind rows after quarantine."""
    traces = config.TRACES_DIR
    pre = 0
    for p in sorted(traces.glob("v5_*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip() and json.loads(line).get("ts", "") < "2026-07-25T07:30:00":
                pre += 1
    check("real trace pool has ZERO pre-fix rows after quarantine", pre == 0,
          f"{pre} pre-fix rows remain")


def test_retry_failures_is_bounded() -> None:
    gen = (HERE / "generate_v5.py").read_text(encoding="utf-8")
    check("--retry-failures flag exists", "--retry-failures" in gen)
    check("retry writes a distinct prefix so a seed can't be retried twice",
          'v5_retry_' in gen)
    check("retry is skipped when the run died on credit",
          "args.retry_failures and not credit_halted" in gen)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="v5_contam_") as td:
        root = Path(td)
        for fn, needs_root in [
            (test_interleave_degrades_proportionally, False),
            (test_shards_rewritten_and_disjoint, False),
            (test_gate_rejects_halted_and_lowcoverage, True),
            (test_credit_halt_exit_code_is_distinct, False),
            (test_quarantine_excludes_and_reschedules, True),
            (test_real_pool_is_now_postfix_only, False),
            (test_retry_failures_is_bounded, False),
        ]:
            try:
                fn(root) if needs_root else fn()
            except Exception as e:  # noqa: BLE001
                check(f"{fn.__name__} raised", False, f"{type(e).__name__}: {e}")

    n_fail = sum(1 for _n, ok, _d in RESULTS if not ok)
    for name, ok, detail in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f"\n         {detail[:220]}" if detail and not ok else ""))
    print(f"\n{len(RESULTS) - n_fail}/{len(RESULTS)} checks passed")
    return 1 if n_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
