"""
Router scaffold interface tests (v6, 2026-09-07). Fully offline: embeddings
are injected, the Ollama fallback is disabled, no head file is read. Run:
    python -m tests.test_router
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.pop("JARVIS_ROUTER", None)
os.environ["JARVIS_ROUTER_EMBED_FALLBACK"] = "none"
os.environ["JARVIS_ROUTER_HEAD"] = str(Path(tempfile.mkdtemp()) / "nohead.npz")

import numpy as np  # noqa: E402

import router  # noqa: E402
from router import features, head, train  # noqa: E402


def _fake_embed(text: str):
    # 8-dim toy embedding: bucket signal lives in the first three dims.
    t = text.lower()
    v = np.zeros(8, dtype=np.float32)
    v[0] = 1.0 if len(t.split()) <= 3 else 0.0
    v[1] = 1.0 if 3 < len(t.split()) <= 8 else 0.0
    v[2] = t.count(" then ") + t.count(" and ")
    v[3:] = 0.1
    return v


def test_flag_off_predict_is_inert():
    assert router.enabled() is False
    out = router.predict("open spotify then play my playlist and turn it up")
    assert out["bucket"] == "standard" and out["trained"] is False
    assert set(out["proba"]) == set(router.BUCKETS)
    print("ok  JARVIS_ROUTER off -> predict() returns standard, untrained, no model")


def test_features_shape_and_none_without_embedding():
    x = features.featurize("open spotify", embedder=_fake_embed)
    assert x is not None and x.shape == (8 + 4,)
    assert features.featurize("open spotify", embedder=lambda t: None) is None
    cf = features.cheap_features("open spotify, then play jazz and turn it up")
    assert cf.shape == (4,) and cf[2] > 0            # conjunction count
    assert features.cheap_features("what time is it")[3] == 1.0
    print("ok  featurize = normalized embedding ++ 4 cheap features; None when no embedding")


def test_head_untrained_then_trained_on_separable_data():
    h = head.Head()
    assert h.trained is False
    assert h.predict(np.zeros((2, 12))) == ["standard", "standard"]
    texts = (["open spotify"] * 6 + ["play the latest jazz album on spotify"] * 6
             + ["open spotify then play jazz and then turn the volume up"] * 6)
    labels = ["trivial"] * 6 + ["standard"] * 6 + ["long-horizon"] * 6
    X = np.stack([features.featurize(t, embedder=_fake_embed) for t in texts])
    meta = h.fit(X, labels, epochs=200)
    assert h.trained and meta["train_acc"] == 1.0, meta
    assert h.predict(X[[0, 6, 12]]) == ["trivial", "standard", "long-horizon"]
    p = h.predict_proba(X[[0]])[0]
    assert abs(float(p.sum()) - 1.0) < 1e-5
    # single-class data must NOT produce a "trained" head
    h2 = head.Head()
    h2.fit(X[:6], labels[:6])
    assert h2.trained is False
    print("ok  numpy logistic head: untrained -> standard; fits separable data; refuses 1 class")


def test_head_save_load_roundtrip():
    h = head.Head()
    texts = ["open spotify"] * 4 + ["open spotify then play jazz and then dance"] * 4
    X = np.stack([features.featurize(t, embedder=_fake_embed) for t in texts])
    h.fit(X, ["trivial"] * 4 + ["long-horizon"] * 4, epochs=100)
    p = Path(tempfile.mkdtemp()) / "head.npz"
    h.save(p)
    h2 = head.Head.load(p)
    assert h2.trained and h2.labels == h.labels
    assert h2.predict(X[[0, 4]]) == ["trivial", "long-horizon"]
    assert head.Head.load_default() is None          # env points at a missing file
    print("ok  head save/load round-trip; load_default() None when absent")


def test_derive_label_rules():
    micro = "qwen3:1.7b"
    base = {"outcome": "success", "config": {"brain_model": "jarvis-brain-v5-30b"},
            "lane": "agent", "route": {"lane": "agent", "smart_lane": {"used": False}},
            "steps": [{"tool": "app_open"}]}
    assert train.derive_label(base, micro) == "standard"
    assert train.derive_label({**base, "outcome": "fail"}, micro) is None
    assert train.derive_label({**base, "config": {"brain_model": "qwen3:1.7b"}}, micro) == "trivial"
    assert train.derive_label({**base, "skillcache": {"hit": True}}, micro) == "trivial"
    assert train.derive_label({**base, "lane": "desktop", "route": {"lane": "desktop"}}, micro) == "trivial"
    assert train.derive_label({**base, "steps": [1, 2, 3]}, micro) == "long-horizon"
    assert train.derive_label({**base, "lane": "planner"}, micro) == "long-horizon"
    assert train.derive_label({**base, "route": {"lane": "agent", "smart_lane": {"used": True}}},
                              micro) == "long-horizon"
    # real-trace shape: no `steps`, tool calls inside model.replies
    real = {**base}
    real.pop("steps")
    real["model"] = {"replies": [{"tool_calls": ["a", "b", "c"]}]}
    assert train.derive_label(real, micro) == "long-horizon"
    print("ok  derive_label: trivial / standard / long-horizon rules, None on non-success")


def test_train_dry_run_on_missing_and_tiny_trace_does_not_save():
    tmp = Path(tempfile.mkdtemp())
    trace = tmp / "decisions.jsonl"
    trace.write_text('{"outcome":"success","lane":"agent","steps":[1],'
                     '"normalize":{"text":"open spotify"}}\n', encoding="utf-8")
    out = tmp / "head.npz"
    assert train.main(["--trace", str(trace), "--out", str(out), "--dry-run"]) == 0
    assert train.main(["--trace", str(trace), "--out", str(out)]) == 0
    assert not out.exists(), "must not save a head from 1 row / 1 class"
    assert train.main(["--trace", str(tmp / "missing.jsonl"), "--out", str(out)]) == 0
    print("ok  train: reports labels; refuses to save below MIN_ROWS / 2 classes")


_TESTS = [
    test_flag_off_predict_is_inert,
    test_features_shape_and_none_without_embedding,
    test_head_untrained_then_trained_on_separable_data,
    test_head_save_load_roundtrip,
    test_derive_label_rules,
    test_train_dry_run_on_missing_and_tiny_trace_does_not_save,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} ROUTER TESTS PASSED")
