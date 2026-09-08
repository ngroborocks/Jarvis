"""
Director trainer tests (router.train_labels) — fully offline: a toy embedder,
a temp labels file, no Ollama, no head file written to the real path. Run:
    python -m tests.test_router_labels

Proves the cross-validation harness is honest (every row predicted out-of-fold
exactly once per seed, folds stratified), the metric math on a known confusion
matrix, that the majority baseline is what the verdict compares against, and
that the verdict refuses to promote a head that does no better than it.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["JARVIS_ROUTER_EMBED_FALLBACK"] = "none"

import numpy as np  # noqa: E402

import router  # noqa: E402
from router import train_labels as tl  # noqa: E402


def test_normalize_bucket():
    assert router.normalize_bucket("long_horizon") == "long-horizon"
    assert router.normalize_bucket(" Trivial ") == "trivial"
    assert router.normalize_bucket("standard") == "standard"
    try:
        router.normalize_bucket("easy")
        assert False, "accepted a non-bucket"
    except ValueError:
        pass
    print("ok  normalize_bucket canonicalises both spellings, rejects junk")


def test_stratified_folds_cover_every_row_once():
    y = ["trivial"] * 30 + ["standard"] * 17 + ["long-horizon"] * 3
    folds = tl.stratified_folds(y, 5, seed=1)
    seen = np.concatenate(folds)
    assert sorted(seen.tolist()) == list(range(len(y)))
    # the 3 long-horizon rows land in 3 distinct folds, 30 trivial -> 6 per fold
    per_fold_triv = [sum(1 for i in f if y[i] == "trivial") for f in folds]
    assert per_fold_triv == [6] * 5
    lh_folds = [j for j, f in enumerate(folds) if any(y[i] == "long-horizon" for i in f)]
    assert len(lh_folds) == 3
    print("ok  stratified folds: every row once, classes dealt evenly")


def test_metrics_on_known_confusion():
    #            pred: triv std long
    cm = np.array([[8, 2, 0],      # true trivial
                   [3, 4, 1],      # true standard
                   [1, 1, 0]])     # true long-horizon
    m = tl.metrics(cm)
    assert m["n"] == 20 and m["accuracy"] == round(12 / 20, 3)
    pc = m["per_class"]
    assert pc["trivial"]["recall"] == 0.8 and pc["trivial"]["precision"] == round(8 / 12, 3)
    assert pc["standard"]["recall"] == 0.5 and pc["standard"]["precision"] == round(4 / 7, 3)
    assert pc["long-horizon"]["recall"] == 0.0 and pc["long-horizon"]["f1"] == 0.0
    # under-routing = std->triv 3 + long->triv 1 + long->std 1
    assert m["under_routed"] == 5 and m["under_route_rate"] == 0.25
    # over-routing = triv->std 2 + triv->long 0 + std->long 1
    assert m["over_routed"] == 3
    print("ok  precision/recall/F1, under- and over-routing counts on a known matrix")


def test_majority_baseline_and_verdict():
    y = ["trivial"] * 90 + ["standard"] * 52 + ["long-horizon"] * 8
    base = tl.majority_baseline(y)
    assert base["predicts"] == "trivial"
    assert base["accuracy"] == 0.6 and base["balanced_accuracy"] == round(1 / 3, 3)
    assert base["under_routed"] == 60                    # every non-trivial row
    std = tl.constant_baseline(y, "standard")
    # always-standard only under-routes the long-horizon rows (30B instead of cloud)
    assert std["under_routed"] == 8 and std["accuracy"] == round(52 / 150, 3)

    def cv(f1, ba, under_rate, triv_recall):
        return {"mean_macro_f1": f1, "mean_balanced_accuracy": ba,
                "pooled": {"under_route_rate": under_rate,
                           "per_class": {"trivial": {"recall": triv_recall}}}}

    # a "cv" no better than majority must not promote
    ok, why = tl.verdict(cv(base["macro_f1"], base["balanced_accuracy"], 0.0, 0.9), base)
    assert ok is False and "FAIL beats majority" in why
    # beats majority, low under-routing, saves compute -> promote
    good = cv(base["macro_f1"] + 0.3, base["balanced_accuracy"] + 0.3, 0.05, 0.7)
    assert tl.verdict(good, base)[0] is True
    # one headline metric up, the other flat -> no
    assert tl.verdict(cv(base["macro_f1"] + 0.3, base["balanced_accuracy"], 0.05, 0.7), base)[0] is False
    # beats majority but under-routes too much -> no (the costly error)
    ok, why = tl.verdict(cv(base["macro_f1"] + 0.3, base["balanced_accuracy"] + 0.3, 0.18, 0.7), base)
    assert ok is False and "FAIL under-route" in why
    # beats majority, safe, but routes almost nothing to the micro tier -> no
    ok, why = tl.verdict(cv(base["macro_f1"] + 0.3, base["balanced_accuracy"] + 0.3, 0.05, 0.3), base)
    assert ok is False and "FAIL trivial recall" in why
    print("ok  verdict: beat majority AND under-route <= cap AND trivial recall >= floor")


def _toy_embed(text: str):
    # separable toy space: dimension by phrase length / conjunctions
    t = text.lower()
    v = np.zeros(6, dtype=np.float32)
    n = len(t.split())
    v[0] = 1.0 if n <= 3 else 0.0
    v[1] = 1.0 if 3 < n <= 8 else 0.0
    v[2] = 1.0 if n > 8 else 0.0
    v[3] = t.count(" then ") + t.count(" and ")
    v[4:] = 0.05
    return v


def test_cross_validate_learns_separable_toy_and_predicts_out_of_fold():
    rows = ([{"prompt": f"open app{i}", "label": "trivial"} for i in range(20)]
            + [{"prompt": f"find the file number {i} and read it", "label": "standard"}
               for i in range(15)]
            + [{"prompt": f"open the folder {i} then list it and then read the changelog and note it",
                "label": "long_horizon"} for i in range(6)])
    rows = [dict(r, label=router.normalize_bucket(r["label"])) for r in rows]
    X, y, source = tl.featurize_rows(rows, cache=None, embedder=_toy_embed)
    assert X.shape == (41, 6 + 4) and source == "unknown"
    cv = tl.cross_validate(X, y, k=5, seeds=(1, 2))
    assert cv["pooled"]["n"] == 82                       # 41 rows x 2 seeds
    assert cv["mean_macro_f1"] > 0.9, cv["mean_macro_f1"]
    assert cv["pooled"]["under_routed"] == 0
    base = tl.majority_baseline(y)
    assert tl.verdict(cv, base)[0] is True
    print("ok  CV pools one out-of-fold prediction per row per seed; toy data is learned")


def test_load_labels_normalises_and_cache_roundtrip():
    tmp = Path(tempfile.mkdtemp())
    lab = tmp / "labels.jsonl"
    lab.write_text(json.dumps({"task_id": "x1", "prompt": "open spotify", "label": "long_horizon"})
                   + "\n" + json.dumps({"task_id": "x2", "prompt": "hi", "label": "trivial"}) + "\n",
                   encoding="utf-8")
    rows = tl.load_labels(lab)
    assert [r["label"] for r in rows] == ["long-horizon", "trivial"]
    cache = tmp / "cache.npz"
    calls = []

    def emb(t):
        calls.append(t)
        return _toy_embed(t)

    tl.featurize_rows(rows, cache=cache, embedder=emb)
    tl.featurize_rows(rows, cache=cache, embedder=emb)
    assert len(calls) == 2, "second pass must hit the cache"
    print("ok  labels normalised on load; embedding cache prevents re-embedding")


if __name__ == "__main__":
    test_normalize_bucket()
    test_stratified_folds_cover_every_row_once()
    test_metrics_on_known_confusion()
    test_majority_baseline_and_verdict()
    test_cross_validate_learns_separable_toy_and_predicts_out_of_fold()
    test_load_labels_normalises_and_cache_roundtrip()
    print("\nALL ROUTER_LABELS TESTS PASSED")
