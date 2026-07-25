"""Ground-truth capture: the Windows UI Automation tree of the CURRENT
foreground window -> (screenshot, truth JSON) under vision_bakeoff/cases/.

Truth element boxes are converted to monitor-LOCAL pixels (same space as
tools.screen_locate's output and the screenshot), so the scorer compares like
for like. UIA gives exact rects, so this is real ground truth — not a model's
opinion.

Requires pywinauto (UIA backend). Run via capture.py on each app screen.
"""
from __future__ import annotations

import ctypes
import json
import shutil
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
CASES_DIR = _HERE / "cases"
# repo root -> Jarvis app dir, so `import tools.screen` resolves.
_JARVIS = _HERE.parents[1] / "Jarvis"
if str(_JARVIS) not in sys.path:
    sys.path.insert(0, str(_JARVIS))

_MIN_SIDE = 8            # px — drop hairline/zero-area nodes
_MAX_COVER = 0.95        # drop nodes that basically ARE the whole window


def _foreground_hwnd() -> int:
    return ctypes.windll.user32.GetForegroundWindow()


def _foreground_title() -> str:
    hwnd = _foreground_hwnd()
    n = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    ctypes.windll.user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value or ""


def enumerate_elements(hwnd: int, mon: dict) -> list[dict]:
    """Named, visible, sensibly-sized UIA elements -> [{id,label,bbox}] in
    monitor-local pixels. Deduped; best-effort per node."""
    from pywinauto import Desktop
    res_w, res_h = int(mon["width"]), int(mon["height"])
    win = Desktop(backend="uia").window(handle=hwnd)
    seen, out = set(), []
    try:
        nodes = win.descendants()
    except Exception:
        nodes = []
    for el in nodes:
        try:
            info = el.element_info
            label = (info.name or "").strip()
            if not label:
                continue
            r = info.rectangle
            x1 = int(r.left) - int(mon["left"])
            y1 = int(r.top) - int(mon["top"])
            x2 = int(r.right) - int(mon["left"])
            y2 = int(r.bottom) - int(mon["top"])
            if x2 - x1 < _MIN_SIDE or y2 - y1 < _MIN_SIDE:
                continue
            if (x2 - x1) * (y2 - y1) > _MAX_COVER * res_w * res_h:
                continue
            # clamp into the captured monitor; skip if it falls outside
            cx1, cy1 = max(0, x1), max(0, y1)
            cx2, cy2 = min(res_w, x2), min(res_h, y2)
            if cx2 - cx1 < _MIN_SIDE or cy2 - cy1 < _MIN_SIDE:
                continue
            key = (label, cx1 // 4, cy1 // 4, cx2 // 4, cy2 // 4)
            if key in seen:
                continue
            seen.add(key)
            out.append({"id": f"el_{len(out) + 1}", "label": label,
                        "bbox": [cx1, cy1, cx2, cy2]})
        except Exception:
            continue
    return out


def capture_current(case_name: str, cases_dir: Path | None = None) -> dict:
    """Screenshot + enumerate the foreground window; write cases/<name>.{png,json}.
    Returns the truth dict."""
    from tools.screen import _take_screenshot_ex
    cases_dir = Path(cases_dir) if cases_dir else CASES_DIR
    cases_dir.mkdir(parents=True, exist_ok=True)

    shot, mon = _take_screenshot_ex()
    hwnd = _foreground_hwnd()
    elements = enumerate_elements(hwnd, mon)

    png = cases_dir / f"{case_name}.png"
    shutil.copyfile(str(shot), str(png))
    truth = {
        "case": case_name,
        "window": _foreground_title(),
        "resolution": [int(mon["width"]), int(mon["height"])],
        "screenshot": png.name,
        "elements": elements,
    }
    (cases_dir / f"{case_name}.json").write_text(
        json.dumps(truth, indent=2), encoding="utf-8")
    return truth
