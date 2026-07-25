"""Tests for per-behavior provider routing (Phase 3) and --categories (Phase 4).

Covers BOTH provider-map shapes (flat and nested), the seed-level routing
decision, shard bucketing, and that the in-code default is untouched when no
map is supplied.

  python test_provider_routing.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import generate_v5 as g  # noqa: E402
import run_bakeoff  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(cond), detail))


def _reset() -> None:
    g.CATEGORY_PROVIDER = {
        "multi_step_plans": "deepseek", "screen_grounded": "deepseek",
        "drive_path": "minimax", "recovery_replan": "minimax",
        "app_resolution": "minimax", "multi_step_honesty": "deepseek",
    }
    g.BEHAVIOR_PROVIDER = {}


def _write(obj) -> str:
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                    encoding="utf-8")
    json.dump(obj, f)
    f.close()
    return f.name


def test_default_untouched() -> None:
    _reset()
    seed = {"category": "screen_grounded", "behavior": "action"}
    check("default routing uses CATEGORY_PROVIDER",
          g.provider_for_seed(seed) == "deepseek")
    check("default BEHAVIOR_PROVIDER is empty", g.BEHAVIOR_PROVIDER == {})


def test_flat_form() -> None:
    _reset()
    g.apply_provider_map(_write({"screen_grounded": "glm"}))
    check("flat form sets the category provider",
          g.provider_for_seed({"category": "screen_grounded",
                               "behavior": "action"}) == "glm")
    check("flat form leaves other categories alone",
          g.provider_for_seed({"category": "drive_path",
                               "behavior": "action"}) == "minimax")


def test_nested_form() -> None:
    _reset()
    g.apply_provider_map(_write({
        "screen_grounded": {"_category": "glm", "action": "kimi",
                             "clarify": "minimax"},
        "drive_path": {"_category": "deepseek"},
    }))
    check("nested: behavior winner wins for that behavior",
          g.provider_for_seed({"category": "screen_grounded",
                               "behavior": "action"}) == "kimi")
    check("nested: a different behavior gets its own winner",
          g.provider_for_seed({"category": "screen_grounded",
                               "behavior": "clarify"}) == "minimax")
    check("nested: behavior with no entry falls back to _category",
          g.provider_for_seed({"category": "screen_grounded",
                               "behavior": "honest_failure"}) == "glm")
    check("nested: _category-only entry applies to all its behaviors",
          g.provider_for_seed({"category": "drive_path",
                               "behavior": "action"}) == "deepseek"
          and g.provider_for_seed({"category": "drive_path",
                                   "behavior": "clarify"}) == "deepseek")
    check("nested: untouched category keeps its default",
          g.provider_for_seed({"category": "app_resolution",
                               "behavior": "action"}) == "minimax")


def test_validation() -> None:
    _reset()
    for bad, label in [
        ({"nope_category": "glm"}, "unknown category"),
        ({"screen_grounded": "not_a_model"}, "unknown provider"),
        ({"screen_grounded": {"_category": "glm", "bogus_behavior": "kimi"}},
         "unknown behavior"),
        ({"screen_grounded": ["glm"]}, "wrong value type"),
    ]:
        try:
            g.apply_provider_map(_write(bad))
            check(f"validation rejects {label}", False, "no SystemExit raised")
        except SystemExit:
            check(f"validation rejects {label}", True)
        _reset()


def test_shard_bucketing_covers_every_provider() -> None:
    _reset()
    g.apply_provider_map(_write({
        "screen_grounded": {"_category": "glm", "action": "kimi"},
        "drive_path": {"_category": "qwen"},
    }))
    seeds = {
        "screen_grounded": [{"id": "a", "category": "screen_grounded",
                             "behavior": "action"},
                            {"id": "b", "category": "screen_grounded",
                             "behavior": "clarify"}],
        "drive_path": [{"id": "c", "category": "drive_path", "behavior": "action"}],
        "multi_step_plans": [{"id": "d", "category": "multi_step_plans",
                              "behavior": "action"}],
    }
    provs = set(g.routed_providers(seeds))
    check("routed_providers spans behavior + category winners",
          provs == {"kimi", "glm", "qwen", "deepseek"}, str(provs))

    import argparse
    args = argparse.Namespace(workers_deepseek=1, workers_minimax=1,
                              workers_per_provider=1)
    orig = g.SHARD_DIR
    g.SHARD_DIR = Path(tempfile.mkdtemp())
    try:
        shards = g.make_shards(seeds, args)
        sharded = {t for t, _p, _f in shards}
        check("make_shards spawns a shard for EVERY routed provider "
              "(none silently unscheduled)", sharded == provs, str(sharded))
        total = sum(len(list(open(f, encoding="utf-8"))) for _t, _p, f in shards)
        check("every seed lands in exactly one shard", total == 4, f"{total} != 4")
    finally:
        g.SHARD_DIR = orig
    _reset()


def test_bakeoff_nested_winners() -> None:
    cells = {
        ("kimi", "screen_grounded"): {
            "n": 20, "pass": 10, "pass_rate": 0.5, "cost": 1.0,
            "cost_per_pass": 0.1, "median_wall_s": 2.0,
            "behaviors": {"action": {"n": 10, "pass": 9, "pass_rate": 0.9},
                          "clarify": {"n": 10, "pass": 1, "pass_rate": 0.1}}},
        ("glm", "screen_grounded"): {
            "n": 20, "pass": 12, "pass_rate": 0.6, "cost": 2.0,
            "cost_per_pass": 0.17, "median_wall_s": 5.0,
            "behaviors": {"action": {"n": 10, "pass": 2, "pass_rate": 0.2},
                          "clarify": {"n": 10, "pass": 10, "pass_rate": 1.0}}},
    }
    nested = run_bakeoff.winners_nested(cells)
    sg = nested["screen_grounded"]
    check("nested winner: category-level goes to the higher overall rate",
          sg["_category"] == "glm", str(sg))
    check("nested winner: action goes to the better ACTION model",
          sg["action"] == "kimi", str(sg))
    check("nested winner: clarify goes to the better CLARIFY model",
          sg["clarify"] == "glm", str(sg))
    check("nested winner output is consumable by apply_provider_map",
          isinstance(sg, dict) and "_category" in sg)

    _reset()
    g.apply_provider_map(_write(nested))
    check("round-trip: bake-off output routes correctly in generate_v5",
          g.provider_for_seed({"category": "screen_grounded",
                               "behavior": "action"}) == "kimi")
    _reset()


def test_categories_filter() -> None:
    check("generate_v5 parse_categories accepts a subset",
          g.parse_categories("screen_grounded,drive_path")
          == ["screen_grounded", "drive_path"])
    check("generate_v5 parse_categories None -> all",
          g.parse_categories(None) is None)
    try:
        g.parse_categories("not_a_category")
        check("generate_v5 parse_categories rejects unknown", False)
    except SystemExit:
        check("generate_v5 parse_categories rejects unknown", True)

    check("run_bakeoff parse_categories accepts a subset",
          run_bakeoff.parse_categories("drive_path") == ["drive_path"])
    check("run_bakeoff parse_categories None -> all six",
          len(run_bakeoff.parse_categories(None)) == 6)
    check("run_bakeoff default candidates dropped qwen",
          "qwen" not in run_bakeoff.CANDIDATES_DEFAULT
          and len(run_bakeoff.CANDIDATES_DEFAULT) == 4,
          str(run_bakeoff.CANDIDATES_DEFAULT))
    check("run_bakeoff can still opt qwen back in",
          "qwen" in run_bakeoff.parse_candidates("minimax,qwen"))


def main() -> int:
    for fn in [test_default_untouched, test_flat_form, test_nested_form,
               test_validation, test_shard_bucketing_covers_every_provider,
               test_bakeoff_nested_winners, test_categories_filter]:
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            check(f"{fn.__name__} raised", False, f"{type(e).__name__}: {e}")
    n_fail = sum(1 for _n, ok, _d in RESULTS if not ok)
    for name, ok, detail in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f"\n         {detail}" if not ok and detail else ""))
    print(f"\n{len(RESULTS) - n_fail}/{len(RESULTS)} checks passed")
    return 1 if n_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
