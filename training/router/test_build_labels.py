"""Tests for build_labels.py — label derivation from the bake-off results.

    python test_build_labels.py

Proves (a) the re-grade reproduces BAKEOFF_RESULTS.md's per-candidate pass
counts exactly, so the labels rest on the same grader as the headline table;
(b) the cheapest-tier rule is applied consistently on every row of the written
file; (c) the written file covers all 150 holdout tasks once each.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_labels as bl  # noqa: E402

# Pass counts from BAKEOFF_RESULTS.md (2026-09-07, grade_v2).
BAKEOFF_PASS = {"qwen3:30b-a3b": 100, "jarvis-brain-v4-30b": 128,
                "jarvis-brain-v5-30b": 129, "qwen3:8b": 116, "qwen3:1.7b": 90,
                "hermes3:8b": 61, "llama3.1:8b": 69}


def test_regrade_matches_bakeoff_results():
    tasks = bl._load_jsonl(bl.HOLDOUT)
    holdout = {t["id"]: t for t in tasks}
    for cand, fn in bl.RESULT_FILES.items():
        g = bl.regrade(bl._load_jsonl(bl.EVAL / fn), holdout)
        assert len(g) == 150, (cand, len(g))
        assert sum(g.values()) == BAKEOFF_PASS[cand], (cand, sum(g.values()))
    print("ok  re-grade reproduces every BAKEOFF_RESULTS.md pass count")


def test_label_rule():
    assert bl.derive_label({"qwen3:1.7b": True, "qwen3:8b": False}) == "trivial"
    assert bl.derive_label({"qwen3:1.7b": False, "qwen3:8b": True}) == "standard"
    assert bl.derive_label({"qwen3:1.7b": False, "jarvis-brain-v5-30b": True}) == "standard"
    # stock 30B / hermes / llama passing does NOT make a task standard
    assert bl.derive_label({"qwen3:30b-a3b": True, "hermes3:8b": True,
                            "llama3.1:8b": True}) == "long-horizon"
    assert bl.derive_label({}) == "long-horizon"
    print("ok  cheapest-tier label rule")


def test_written_file_is_consistent():
    rows = [json.loads(l) for l in bl.OUT.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(rows) == 150 and len({r["task_id"] for r in rows}) == 150
    ids = {t["id"] for t in bl._load_jsonl(bl.HOLDOUT)}
    assert {r["task_id"] for r in rows} == ids
    for r in rows:
        assert r["label"] in bl.LABELS
        passed = {c: True for c in r["candidates_passed"]}
        assert bl.derive_label(passed) == r["label"], r["task_id"]
        assert r["prompt"]
    s = bl.summarize(rows)
    assert sum(s["balance"].values()) == 150
    print(f"ok  router_labels.jsonl: 150 rows, rule-consistent, balance={s['balance']}")


if __name__ == "__main__":
    test_regrade_matches_bakeoff_results()
    test_label_rule()
    test_written_file_is_consistent()
    print("\nALL BUILD_LABELS TESTS PASSED")
