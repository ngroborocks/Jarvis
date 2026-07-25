"""Pure geometry scorers for the bake-off (no I/O, no models — fully testable).

A box is [x1, y1, x2, y2] in screen pixels with x1<x2, y1<y2.
  - PRIMARY metric: click-point-in-true-box. The click point is the centroid of
    the predicted box; a locate is "correct" if that point lands inside the true
    element box (that is exactly what a click would do).
  - SECONDARY metric: IoU of predicted vs. true box (overlap quality).
"""
from __future__ import annotations


def centroid(box) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def point_in_box(pt, box) -> bool:
    x, y = pt
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _area(box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def iou(a, b) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = _area(a) + _area(b) - inter
    return inter / union if union > 0 else 0.0


def click_hits(pred_box, true_box) -> bool:
    """PRIMARY: does the predicted box's click-point land inside the true box?"""
    return point_in_box(centroid(pred_box), true_box)
