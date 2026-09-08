"""
Vision-guided screen control (Computer Control Loop, Layer 2 — see CLAUDE.md).

Gives Jarvis hands to go with its eyes: the local VLM (qwen2.5vl) looks at a
screenshot and returns the pixel coordinates of a named element ("the submit
button"); pyautogui then moves the real cursor and clicks/types/scrolls.
Works on ANY app because it sees the screen like a human — no per-app API.

Registered tools:
  screen_click(target)   locate the named element and click it
  screen_type(text)      type into whatever currently has focus
  screen_press(key)      press one whitelisted key (enter, tab, escape, ...)
  screen_scroll(dir)     scroll up/down at the current position

Safety (hard rules, CLAUDE.md "Computer Control Loop"):
  - STOP (F5) aborts before any action fires.
  - Rule #2: refuses while a Valorant window is in the foreground.
  - Rule #8 spirit: refuses to click/type into Jarvis's own windows.
  - Danger targets (submit/buy/send/delete/pay...) stage a confirm question
    instead of clicking — Neil's "yes" fires the actual click.
  - Key whitelist: F-keys are EXCLUDED (F5-F8 are the kill switches; pressing
    them via injection would trip Jarvis's own global hooks).
  - pyautogui FAILSAFE stays on: slam the mouse into the top-left corner to
    abort any in-flight action.
  - Every action is written to the telemetry feed (state_bus.event).

pyautogui is imported lazily — the voice stack runs fine without it.
"""

import ctypes
import json
import os
import re

from state import STOP
from tools import config, registry  # noqa: F401  (config kept for parity)

# Targets whose CLICK is irreversible/external — confirm-gated (CLAUDE.md:
# "delete, send, post, pay, overwrite, purchase" + close kin).
_DANGER_TARGET = re.compile(
    r"\b(submit|send|buy|purchase|pay|order|checkout|delete|remove|post|"
    r"publish|sign|agree|accept|confirm|apply|save|install|uninstall)\b", re.I)

# Keys Jarvis may press. NO F-keys (kill switches!), no modifier combos yet.
_KEYS = {
    "enter": "enter", "return": "enter", "tab": "tab", "escape": "esc",
    "esc": "esc", "space": "space", "spacebar": "space",
    "up": "up", "down": "down", "left": "left", "right": "right",
    "page up": "pageup", "pageup": "pageup",
    "page down": "pagedown", "pagedown": "pagedown",
    "home": "home", "end": "end",
    "backspace": "backspace", "delete": "delete",
}

_TYPE_LIMIT = 500          # chars per screen_type call — a leash, not a wall


def _foreground_title() -> str:
    """Title of the window that would receive the click/keys."""
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        n = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value or ""
    except Exception:
        return ""


def _guard() -> str | None:
    """Return a refusal string if acting right now is forbidden, else None."""
    if STOP.is_set():
        return "Stopped, sir."
    fg = _foreground_title().lower()
    if "valorant" in fg:
        return ("Valorant is in the foreground, sir — I never send input "
                "into the game. (Hard rule.)")
    if "jarvis" in fg:
        return ("That's my own window in the foreground, sir — I don't "
                "drive my own controls. (Rule eight.)")
    return None


def _event(msg: str) -> None:
    try:
        from ui import state_bus
        state_bus.event(msg)
    except Exception:
        pass


def _verify_sw():
    try:
        from dispatch import dtrace
        return dtrace.stopwatch()
    except Exception:
        return lambda: None


def _trace_verify(kind, expected, match, because, observed=None, ms=None) -> None:
    """Record what the post-action look ACTUALLY observed (H10). Observe-only:
    nothing about the click's behaviour or spoken reply changes here."""
    try:
        from dispatch import dtrace
        dtrace.annotate_step(verified={"kind": kind, "expected": expected,
                                       "match": match, "observed": observed,
                                       "because": because, "ms": ms})
    except Exception:
        pass


# ---------------------------------------------------------------- locating
#
# Grounding protocol (calibrated 2026-06-12 on hardware): qwen2.5vl answers
# its NATIVE grounding phrasing ("output bbox coordinates using JSON format")
# but refuses invented formats, and its coordinate space can drift from the
# sent image size. Fix: ask for the bbox of the ENTIRE image first — that
# anchor reveals the model's coordinate grid, and the target scales through
# it to real screen pixels regardless of any internal resize.

_JSON_RE = re.compile(r"\{[^{}]*\}")
_BOX_RE = re.compile(
    r'"label"\s*:\s*"(?P<label>[^"]*)"|'
    r'"(?:bbox_2d|bbox|box)"\s*:\s*\[\s*(?P<b>\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+)\s*\]')


def _parse_boxes(reply: str) -> list[tuple[str, list[int] | None]]:
    """[(label, [x1,y1,x2,y2] | None), ...] from the model's JSON answer."""
    txt = re.sub(r"```(?:json)?", " ", reply or "")
    try:
        data = json.loads(txt.strip())
        if isinstance(data, dict):
            data = [data]
        out = []
        for entry in data:
            if not isinstance(entry, dict):
                continue
            box = entry.get("bbox_2d") or entry.get("bbox") or entry.get("box")
            label = str(entry.get("label", ""))
            if isinstance(box, (list, tuple)) and len(box) == 4:
                out.append((label, [int(v) for v in box]))
            else:
                out.append((label, None))
        if out:
            return out
    except (ValueError, TypeError):
        pass
    # Regex fallback: pair labels and boxes in order of appearance.
    out, label = [], ""
    for m in _BOX_RE.finditer(txt):
        if m.group("label") is not None:
            label = m.group("label")
        else:
            nums = [int(v) for v in re.split(r"\s*,\s*", m.group("b"))]
            out.append((label, nums))
            label = ""
    return out


def _parse_point(reply: str) -> tuple[int, int] | None:
    """Pull a point out of the VLM's reply. Accepts {"x":..,"y":..},
    {"bbox"/"bbox_2d": [x1,y1,x2,y2]}, or a bare [x1,y1,x2,y2] / [x,y]."""
    m = _JSON_RE.search(reply or "")
    if m:
        try:
            data = json.loads(m.group(0))
            if "error" in data:
                return None
            if "x" in data and "y" in data:
                return int(data["x"]), int(data["y"])
            box = data.get("bbox") or data.get("bbox_2d") or data.get("box")
            if isinstance(box, (list, tuple)) and len(box) == 4:
                return (int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2))
        except (ValueError, TypeError):
            pass
    m = re.search(r"\[\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*(\d+)\s*,\s*(\d+))?\s*\]",
                  reply or "")
    if m:
        x1, y1, x2, y2 = (m.group(1), m.group(2), m.group(3), m.group(4))
        if x2 and y2:
            return (int((int(x1) + int(x2)) / 2), int((int(y1) + int(y2)) / 2))
        return int(x1), int(y1)
    return None


def _locate(target: str) -> tuple[int, int]:
    """Screenshot of the active monitor -> local VLM grounding -> VIRTUAL
    desktop coordinates (multi-monitor safe: Neil's top display starts at
    y=-1440)."""
    from tools.screen import _take_screenshot_ex
    model = os.getenv("JARVIS_VISION_MODEL", "qwen2.5vl:7b").strip()
    if not model:
        raise registry.ToolError(
            "local vision is disabled (JARVIS_VISION_MODEL empty) — "
            "I can't find things on screen without it")
    shot, mon = _take_screenshot_ex()
    # Downscale like screen_describe does (context size + speed), but KEEP
    # the scale so the click lands at the real resolution.
    img, scale = shot, 1.0
    try:
        from PIL import Image
        full = Image.open(shot)
        s = 1344 / max(full.size)
        if s < 1.0:
            small = full.resize((round(full.size[0] * s),
                                 round(full.size[1] * s)))
            img = shot.with_name("latest_small.png")
            small.save(img)
            scale = s
    except Exception:
        pass
    import ollama
    resp = ollama.chat(model=model, options={"num_ctx": 8192}, messages=[{
        "role": "user",
        "content": ("First output the bbox of the ENTIRE image, then the "
                    f'bbox of "{target}". Output both bbox coordinates '
                    "using JSON format with labels. If the target is not "
                    "visible, give the target a null bbox."),
        "images": [str(img)],
    }])
    raw = (resp["message"].get("content") or "").strip()
    boxes = _parse_boxes(raw)

    def _is_anchor(label: str) -> bool:
        low = label.lower()
        return "image" in low or "entire" in low or "screen" == low

    anchor = next((b for l, b in boxes if b and _is_anchor(l)), None)
    tbox = next((b for l, b in boxes if b and not _is_anchor(l)), None)
    if tbox is None:
        pt = _parse_point(raw)              # point-style answer fallback
        if pt is None:
            raise registry.ToolError(f"I can't see {target!r} on the screen")
        tbox = [pt[0], pt[1], pt[0], pt[1]]
    # The anchor IS the model's coordinate grid; without one, assume it used
    # the sent image's size (captured dims * scale). Map grid -> monitor ->
    # virtual desktop.
    gw = anchor[2] if anchor else max(1, round(mon["width"] * scale))
    gh = anchor[3] if anchor else max(1, round(mon["height"] * scale))
    x = mon["left"] + int((tbox[0] + tbox[2]) / 2 * mon["width"] / max(1, gw))
    y = mon["top"] + int((tbox[1] + tbox[3]) / 2 * mon["height"] / max(1, gh))
    if not (mon["left"] <= x < mon["left"] + mon["width"]
            and mon["top"] <= y < mon["top"] + mon["height"]):
        raise registry.ToolError(
            f"the vision model gave an off-screen position for {target!r}")
    return x, y


# ------------------------------------------------------------------ actions

def _verify_click(target: str) -> str:
    """The CHECK in look->do->check: after a click, look again and say what
    actually happened — one short sentence, never a guess. Best-effort: any
    failure returns '' and the click is still reported. JARVIS_CLICK_VERIFY=off
    skips it (saves ~5-10s per click)."""
    if os.getenv("JARVIS_CLICK_VERIFY", "on").strip().lower() in (
            "off", "0", "no", "false"):
        return ""
    try:
        import time as _t
        _t.sleep(0.8)                      # let the UI react before looking
        from tools.screen import _take_screenshot
        import ollama
        from PIL import Image
        shot = _take_screenshot()
        img = Image.open(shot)
        s = 1344 / max(img.size)
        small = shot
        if s < 1.0:
            small = shot.with_name("latest_small.png")
            img.resize((round(img.size[0] * s),
                        round(img.size[1] * s))).save(small)
        model = os.getenv("JARVIS_VISION_MODEL", "qwen2.5vl:7b").strip()
        if not model:
            return ""
        resp = ollama.chat(model=model, options={"num_ctx": 8192}, messages=[{
            "role": "user",
            "content": (f'I just clicked "{target}". In ONE short factual '
                        "sentence: what is on screen now / did anything open "
                        "or change? No markdown."),
            "images": [str(small)],
        }])
        out = (resp["message"].get("content") or "").strip()
        return out[:200]
    except Exception:
        return ""


def _do_click(target: str, x: int, y: int) -> str:
    blocked = _guard()                 # re-check at fire time (confirm path)
    if blocked:
        return blocked
    # Raw Win32 instead of pyautogui: pyautogui clamps to the PRIMARY
    # monitor, which would make Neil's top display (negative y) unclickable.
    u32 = ctypes.windll.user32
    u32.SetCursorPos(x, y)
    u32.mouse_event(0x0002, 0, 0, 0, 0)   # MOUSEEVENTF_LEFTDOWN
    u32.mouse_event(0x0004, 0, 0, 0, 0)   # MOUSEEVENTF_LEFTUP
    _event(f"screen: click {target[:24]} @ ({x},{y})")
    _vsw = _verify_sw()
    checked = _verify_click(target)
    # H10 (observe only). `match` is None because _verify_click returns PROSE —
    # a sentence describing the screen, which nothing can branch on. That is
    # precisely the gap Phase 4.1 closes by giving it the frozen
    # screen_verify(expected) -> {expected, observed, match} contract. Recording
    # it as None here is honest: we verified, and we cannot say whether it passed.
    _trace_verify("vision", f"click on {target[:60]!r} had an effect", None,
                  ("VLM described the post-click screen; prose result is not "
                   "machine-checkable (see V6_PLAN Phase 4.1)" if checked else
                   "no post-click description available "
                   "(JARVIS_CLICK_VERIFY off, or the VLM failed)"),
                  observed=checked or None, ms=_vsw())
    if checked:
        return f"Clicked {target}, sir. {checked}"
    return f"Clicked {target}, sir."


def _screen_click(target: str) -> str:
    target = (target or "").strip()
    if not target:
        raise registry.ToolError("click what, sir?")
    blocked = _guard()
    if blocked:
        return blocked
    try:
        x, y = _locate(target)
    except registry.ToolError as e:
        if "can't see" not in str(e):
            raise
        # LOOK feedback (the loop's honest miss-report): say what IS visible
        # so Neil can rephrase, instead of a bare "not found".
        try:
            from tools.screen import _ollama_describe, _take_screenshot
            seen = _ollama_describe(_take_screenshot())[:180]
            raise registry.ToolError(
                f"I can't find {target!r} on the screen. What I do see: "
                f"{seen}") from e
        except registry.ToolError:
            raise
        except Exception:
            raise e
    if _DANGER_TARGET.search(target):
        from tools import confirm
        return confirm.stage(
            f"Clicking {target} at {x}, {y} — that may submit or change "
            "something",
            lambda t=target, px=x, py=y: _do_click(t, px, py))
    return _do_click(target, x, y)


def _screen_type(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise registry.ToolError("type what, sir?")
    if len(text) > _TYPE_LIMIT:
        raise registry.ToolError(f"that's over {_TYPE_LIMIT} characters — "
                                 "too much to type in one go")
    blocked = _guard()
    if blocked:
        return blocked
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.write(text, interval=0.02)
    _event(f"screen: typed {text[:24]!r} into {_foreground_title()[:24]!r}")
    return f"Typed it into {_foreground_title() or 'the focused window'}, sir."


def _screen_press(key: str) -> str:
    k = (key or "").strip().lower().rstrip(".!? ")
    mapped = _KEYS.get(k)
    if mapped is None:
        raise registry.ToolError(
            f"I don't press {key!r} — only "
            f"{', '.join(sorted(set(_KEYS)))}. (F-keys are my kill "
            "switches.)")
    blocked = _guard()
    if blocked:
        return blocked
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.press(mapped)
    _event(f"screen: press {mapped}")
    return f"Pressed {k}, sir."


def _screen_scroll(direction: str = "down") -> str:
    d = (direction or "down").strip().lower()
    if d not in ("up", "down"):
        raise registry.ToolError("I scroll up or down, sir.")
    blocked = _guard()
    if blocked:
        return blocked
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.scroll(600 if d == "up" else -600)
    _event(f"screen: scroll {d}")
    return f"Scrolled {d}, sir."


registry.register("screen_click", _screen_click,
                  description="Find a named element on the screen (button, "
                              "link, field...) and click it with the mouse.")
registry.register("screen_type", _screen_type,
                  description="Type text into whatever currently has focus.")
registry.register("screen_press", _screen_press,
                  description="Press one key: enter, tab, escape, arrows...")
registry.register("screen_scroll", _screen_scroll,
                  description="Scroll the screen up or down.")
