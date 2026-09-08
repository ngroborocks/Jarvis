"""Bake-off tests: pure scorers + the full mock pipeline (zero model calls).

Run: python -m training.vision_bakeoff.test_bakeoff   (from the repo root)
"""
from __future__ import annotations

import sys

from training.vision_bakeoff import ground_truth, run_vision_bakeoff as rb, scoring


def test_centroid_and_point_in_box():
    assert scoring.centroid([0, 0, 10, 10]) == (5.0, 5.0)
    assert scoring.point_in_box((5, 5), [4, 4, 6, 6]) is True
    assert scoring.point_in_box((5, 5), [6, 6, 8, 8]) is False
    print("ok centroid_and_point_in_box")


def test_iou_known_value():
    a, b = [0, 0, 10, 10], [5, 5, 15, 15]
    assert abs(scoring.iou(a, b) - 25.0 / 175.0) < 1e-9
    assert scoring.iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0
    assert abs(scoring.iou(a, a) - 1.0) < 1e-9
    print("ok iou_known_value")


def test_click_hits_primary_metric():
    # predicted box centroid lands inside the true box -> hit, even w/ imperfect IoU
    assert scoring.click_hits([8, 8, 14, 14], [0, 0, 12, 12]) is True
    assert scoring.click_hits([40, 40, 50, 50], [0, 0, 12, 12]) is False
    print("ok click_hits_primary_metric")


def test_best_prediction_and_sample():
    els = [{"bbox": [0, 0, 1, 1], "conf": 0.3}, {"bbox": [1, 1, 2, 2], "conf": 0.9}]
    assert rb._best_prediction(els)["conf"] == 0.9
    assert rb._best_prediction([]) is None
    truth = {"elements": [{"bbox": [i, i, i + 1, i + 1]} for i in range(20)]}
    assert len(rb._sample_targets(truth, 5)) == 5
    print("ok best_prediction_and_sample")


def test_mock_pipeline_green():
    cases = [{
        "case": "syn", "window": "M", "resolution": [1920, 1080], "_image": "",
        "elements": [
            {"id": "el_1", "label": "Play", "bbox": [100, 400, 160, 440]},
            {"id": "el_2", "label": "Search", "bbox": [900, 40, 1100, 80]},
        ]}]
    results = rb.run(cases, rb.CANDIDATES, mock=True)
    assert results, "no candidates ran"
    for model, r in results.items():
        assert r["hit_rate"] == 1.0, (model, r)
        assert r["mean_iou"] > 0.99, (model, r)
    print("ok mock_pipeline_green")


def test_ground_truth_module_shape():
    # live UIA enumeration needs a focused window (operator does that in capture);
    # here just prove the module + entry points are wired.
    assert ground_truth.CASES_DIR.name == "cases"
    assert hasattr(ground_truth, "capture_current")
    assert hasattr(ground_truth, "enumerate_elements")
    print("ok ground_truth_module_shape")


_TESTS = [test_centroid_and_point_in_box, test_iou_known_value,
          test_click_hits_primary_metric, test_best_prediction_and_sample,
          test_mock_pipeline_green, test_ground_truth_module_shape]


if __name__ == "__main__":
    fails = 0
    for t in _TESTS:
        try:
            t()
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"FAIL {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(_TESTS) - fails}/{len(_TESTS)} passed")
    sys.exit(1 if fails else 0)
