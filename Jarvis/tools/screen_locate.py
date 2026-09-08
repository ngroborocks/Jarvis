"""screen_locate — the runtime bridge between the vision model and the brain.

Screenshot -> local VLM grounding -> the FROZEN SCREEN_TOOLS_SPEC JSON the brain
consumes:

    {"elements": [{"id","label","bbox":[x1,y1,x2,y2],"conf"}], "window", "resolution"}

(see training/SCREEN_TOOLS_SPEC.md). bboxes are in monitor-LOCAL screen pixels,
`0 <= x1 < x2 <= resolution[0]`, `0 <= y1 < y2 <= resolution[1]`.

Design notes:
  - Read-only: it captures and reports; it NEVER moves the mouse or clicks.
  - VLM backend is pluggable via JARVIS_VISION_MODEL (default qwen2.5vl:7b) over
    Ollama; `chat_fn` is injectable so the parser/scaler/scoring path is testable
    and the bake-off can swap candidate models with zero coupling.
  - Coordinate grid: like screen_control._locate, we ask the VLM for the bbox of
    the ENTIRE image first ("image" anchor). That anchor IS the model's internal
    coordinate grid, so target boxes map to true resolution regardless of any
    resize the model did. Without an anchor we assume the model used the sent
    (possibly downscaled) image's pixel dims.
  - Honesty: a target the model can't place gets NO box — we emit an empty
    `elements` list rather than a guessed one.

If `app` is given the tool focuses that window first (window_focus) and takes a
fresh screenshot, so grounding runs against the intended window.
"""
from __future__ import annotations

import json
import os
import re

from tools import registry

_DEFAULT_MODEL = "qwen2.5vl:7b"
_MAX_DIM = 1344          # downscale sent to the VLM (speed + context), scale kept
# When the VLM gives no per-element confidence we attach this documented prior
# (NOT a calibrated certainty) — the schema requires a conf field.
_DEFAULT_CONF = 0.8


def model_name() -> str:
    return os.getenv("JARVIS_VISION_MODEL", _DEFAULT_MODEL).strip()


# ------------------------------------------------------------------ parsing
_BOX_RE = re.compile(
    r'"label"\s*:\s*"(?P<label>[^"]*)"'
    r'|"conf(?:idence)?"\s*:\s*(?P<conf>[0-9.]+)'
    r'|"(?:bbox_2d|bbox|box)"\s*:\s*\[\s*(?P<b>-?\d+\s*,\s*-?\d+\s*,\s*-?\d+\s*,\s*-?\d+)\s*\]')


def _coerce_conf(raw) -> float:
    try:
        c = float(raw)
    except (TypeError, ValueError):
        return _DEFAULT_CONF
    if c > 1.0:                      # model answered 0-100
        c = c / 100.0
    return max(0.0, min(1.0, c))


def _entry_box(entry: dict):
    box = entry.get("bbox_2d") or entry.get("bbox") or entry.get("box")
    if isinstance(box, (list, tuple)) and len(box) == 4:
        try:
            return [int(round(float(v))) for v in box]
        except (TypeError, ValueError):
            return None
    return None


def parse_reply(reply: str) -> list[dict]:
    """Defensive parse of the VLM answer -> [{'label','box'|None,'conf'}].

    Tries strict JSON first, then a label/box/conf regex sweep. Never raises."""
    txt = re.sub(r"```(?:json)?", " ", reply or "").strip()
    # 1) strict JSON (object or array)
    try:
        data = json.loads(txt)
        if isinstance(data, dict):
            data = [data]
        if isinstance(data, list):
            out = []
            for e in data:
                if not isinstance(e, dict):
                    continue
                out.append({"label": str(e.get("label", "")),
                            "box": _entry_box(e),
                            "conf": _coerce_conf(e.get("conf", e.get("confidence")))})
            if out:
                return out
    except (ValueError, TypeError):
        pass
    # 2) regex fallback: accumulate label/conf until a box closes an element
    out, label, conf = [], "", _DEFAULT_CONF
    for m in _BOX_RE.finditer(txt):
        if m.group("label") is not None:
            label = m.group("label")
        elif m.group("conf") is not None:
            conf = _coerce_conf(m.group("conf"))
        else:
            nums = [int(v) for v in re.split(r"\s*,\s*", m.group("b"))]
            out.append({"label": label, "box": nums, "conf": conf})
            label, conf = "", _DEFAULT_CONF
    return out


def _is_anchor(label: str) -> bool:
    low = (label or "").lower()
    return "entire" in low or low in ("image", "screen", "the image", "whole image")


def scale_box(box, grid_w: int, grid_h: int, res_w: int, res_h: int):
    """Map a VLM-grid box to true screen pixels, clamped + ordered (x1<x2,y1<y2)."""
    gw, gh = max(1, grid_w), max(1, grid_h)
    xs = sorted((box[0] * res_w / gw, box[2] * res_w / gw))
    ys = sorted((box[1] * res_h / gh, box[3] * res_h / gh))
    x1 = max(0, min(res_w, int(round(xs[0]))))
    x2 = max(0, min(res_w, int(round(xs[1]))))
    y1 = max(0, min(res_h, int(round(ys[0]))))
    y2 = max(0, min(res_h, int(round(ys[1]))))
    if x2 <= x1:
        x2 = min(res_w, x1 + 1)
    if y2 <= y1:
        y2 = min(res_h, y1 + 1)
    return [x1, y1, x2, y2]


# ------------------------------------------------------------------ prompt / vlm
def build_prompt(query: str) -> str:
    return (
        "You are a precise UI element locator. Look at the screenshot. "
        "First output one object with label \"image\" whose bbox is the ENTIRE "
        "image [0,0,width,height]. Then output one object for EACH visible UI "
        f"element that matches: \"{query}\". Each object must be "
        '{"label": <short visible text>, "bbox": [x1,y1,x2,y2], "conf": <0..1>}. '
        "Output ONLY a JSON array. If nothing matches, output just the image "
        "anchor object and no element objects — never invent an element.")


def _downscale(image_path: str):
    """Return (sent_path, sent_w, sent_h). Downscales to _MAX_DIM if larger."""
    try:
        from PIL import Image
        from pathlib import Path
        full = Image.open(image_path)
        w, h = full.size
        s = _MAX_DIM / max(w, h)
        if s < 1.0:
            small = Path(image_path).with_name("locate_small.png")
            full.resize((round(w * s), round(h * s))).save(small)
            return str(small), round(w * s), round(h * s)
        return str(image_path), w, h
    except Exception:
        return str(image_path), 0, 0


def _ollama_vlm(model: str, image_path: str, prompt: str) -> str:
    import ollama
    resp = ollama.chat(model=model, options={"num_ctx": 8192}, messages=[{
        "role": "user", "content": prompt, "images": [image_path]}])
    return (resp["message"].get("content") or "").strip()


def ground(image_path: str, query: str, *, resolution, model: str | None = None,
           chat_fn=None) -> list[dict]:
    """Ground `query` in `image_path` -> spec `elements` list at `resolution`.

    `resolution` = (res_w, res_h) true monitor pixels. `chat_fn(model,
    image_path, prompt) -> reply` is injectable (tests / bake-off / --mock)."""
    res_w, res_h = int(resolution[0]), int(resolution[1])
    model = model or model_name()
    sent, sw, sh = _downscale(image_path)
    prompt = build_prompt(query)
    reply = (chat_fn(model, sent, prompt) if chat_fn is not None
             else _ollama_vlm(model, sent, prompt))
    parsed = parse_reply(reply)

    anchor = next((e["box"] for e in parsed if e["box"] and _is_anchor(e["label"])), None)
    if anchor:
        grid_w, grid_h = anchor[2] - anchor[0], anchor[3] - anchor[1]
    else:
        grid_w, grid_h = (sw or res_w), (sh or res_h)

    elements = []
    for e in parsed:
        if e["box"] is None or _is_anchor(e["label"]):
            continue                      # honest miss: no box -> no element
        elements.append({
            "id": f"el_{len(elements) + 1}",
            "label": e["label"],
            "bbox": scale_box(e["box"], grid_w, grid_h, res_w, res_h),
            "conf": round(float(e["conf"]), 4),
        })
    return elements


# ------------------------------------------------------------------ the tool
def _foreground_title() -> str:
    try:
        import ctypes
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        n = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value or ""
    except Exception:
        return ""


def locate(query: str, app: str | None = None, *, model: str | None = None,
           chat_fn=None) -> dict:
    """Spec dict: {elements, window, resolution}. Read-only (never clicks)."""
    query = (query or "").strip()
    if not query:
        raise registry.ToolError("locate what, sir?")
    if not (model or model_name()):
        raise registry.ToolError(
            "local vision is disabled (JARVIS_VISION_MODEL empty) — "
            "I can't locate things on screen without it")
    if app:
        try:
            registry.run("window_focus", app)     # best-effort precondition
        except Exception:
            pass
    from tools.screen import _take_screenshot_ex
    shot, mon = _take_screenshot_ex()
    res_w, res_h = int(mon["width"]), int(mon["height"])
    elements = ground(str(shot), query, resolution=(res_w, res_h),
                      model=model, chat_fn=chat_fn)
    return {"elements": elements, "window": _foreground_title(),
            "resolution": [res_w, res_h]}


def _screen_locate(query: str, app: str | None = None) -> str:
    """Registered tool wrapper: returns the spec dict as JSON for the brain."""
    return json.dumps(locate(query, app))


registry.register(
    "screen_locate", _screen_locate,
    description="Look at the screen and locate UI elements matching a query; "
                "returns their labels and pixel boxes as JSON. Read-only — it "
                "never clicks. Optionally focus an app first.")
