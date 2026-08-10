"""
Screen capture + vision describe (Phase 4C).

Captures the primary monitor and optionally sends it to Gemini Flash for a spoken
description. The screenshot is saved to a temp file (not inside the Jarvis project
folder — rule #8). If Gemini key is missing, falls back to just saving the file
and returning the path.

Deps:
  - PIL/Pillow  : screenshot (pip install pillow)
  - mss         : faster multi-monitor capture (pip install mss), falls back to PIL
Both are lazily imported. [FLAG — verify on hardware.]

Registered tools:
  screen_capture()      save screenshot, return path
  screen_describe()     capture + Gemini Flash description
"""

import base64
import json
import os
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from security.paths import assert_safe_file_op
from tools import config, registry

# Screenshots go in the system temp dir (outside the Jarvis folder).
_SCREENSHOT_DIR = Path(tempfile.gettempdir()) / "jarvis_screenshots"


def _capture_path() -> Path:
    _SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    return _SCREENSHOT_DIR / "latest.png"


def _foreground_monitor(monitors: list) -> dict:
    """The monitor holding the foreground window — that's the screen the
    user means by 'my screen'. Neil runs two stacked 2560x1440 displays
    (top at y=-1440), so 'monitors[1]' was capturing the WRONG one half
    the time. Falls back to the primary, then monitors[1]."""
    import ctypes
    try:
        import ctypes.wintypes
        rect = ctypes.wintypes.RECT()
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if hwnd and ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            cx = (rect.left + rect.right) // 2
            cy = (rect.top + rect.bottom) // 2
            for m in monitors[1:]:
                if (m["left"] <= cx < m["left"] + m["width"]
                        and m["top"] <= cy < m["top"] + m["height"]):
                    return m
    except Exception:
        pass
    for m in monitors[1:]:
        if m.get("is_primary"):
            return m
    return monitors[1]


def _take_screenshot_ex() -> "tuple[Path, dict]":
    """Capture the foreground window's monitor. Returns (path, rect) where
    rect = {'left','top','width','height'} in VIRTUAL desktop coords — the
    map a click needs to land on the right monitor."""
    out = _capture_path()
    try:
        import mss                          # pip install mss (preferred)
        import mss.tools
        with mss.mss() as sct:
            monitor = _foreground_monitor(sct.monitors)
            img = sct.grab(monitor)
            mss.tools.to_png(img.rgb, img.size, output=str(out))
            return out, {k: monitor[k] for k in
                         ("left", "top", "width", "height")}
    except ImportError:
        try:
            from PIL import ImageGrab        # pip install pillow (fallback)
            img = ImageGrab.grab()
            img.save(str(out))
            return out, {"left": 0, "top": 0,
                         "width": img.size[0], "height": img.size[1]}
        except ImportError as e:
            raise registry.ToolError(
                "screen_capture needs mss or Pillow (pip install mss pillow).") from e


def _take_screenshot() -> Path:
    """Capture the active screen and return the saved path."""
    return _take_screenshot_ex()[0]


def _gemini_describe(image_path: Path) -> str:
    if not config.GEMINI_API_KEY:
        raise registry.ToolError("no GEMINI_API_KEY — can't describe the screen.")
    with open(image_path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode()
    # Auth via the x-goog-api-key header (current Gemini docs), NOT the legacy
    # ?key= query param — required for the new "AQ." prefixed keys.
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{config.GEMINI_MODEL}:generateContent")
    payload = {
        "contents": [{
            "parts": [
                {"text": ("Describe what is on the screen in two or three spoken "
                          "sentences. Be concise and factual. No markdown.")},
                {"inline_data": {"mime_type": "image/png", "data": img_b64}},
            ]
        }]
    }
    data_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data_bytes, headers={
        "Content-Type": "application/json",
        "x-goog-api-key": config.GEMINI_API_KEY,
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        parts = data["candidates"][0]["content"]["parts"]
        return " ".join(p.get("text", "") for p in parts).strip()
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="ignore").lower()
        except Exception:
            pass
        if e.code in (401, 403) or "suspend" in body or "api key not valid" in body:
            hint = (" Your new AQ. key may not be activated yet — try an AIza key "
                    "from aistudio.google.com/app/apikey."
                    if config.GEMINI_API_KEY.startswith("AQ.") else "")
            raise registry.ToolError(
                f"Gemini rejected the API key (HTTP {e.code}).{hint}") from e
        raise registry.ToolError(f"Gemini vision failed: {e}") from e
    except Exception as e:
        raise registry.ToolError(f"Gemini vision failed: {e}") from e


def _ollama_describe(image_path: Path) -> str:
    """Local vision fallback: describe the screenshot with an Ollama VLM.
    Default qwen2.5vl:7b — strong at reading on-screen text/UI; Ollama swaps
    it in beside/instead of the chat model (a describe turn costs a few extra
    seconds on a 12GB card). Set JARVIS_VISION_MODEL= (empty) to disable."""
    model = os.getenv("JARVIS_VISION_MODEL", "qwen2.5vl:7b").strip()
    if not model:
        raise registry.ToolError("local vision is disabled (JARVIS_VISION_MODEL empty)")
    # Downscale before sending: a full-res screenshot tokenizes past the
    # model's context (4132 tokens > 4096 on first hardware test) and is
    # slower. ~1344px is plenty to read UI text.
    img_for_model = image_path
    try:
        from PIL import Image
        img = Image.open(image_path)
        scale = 1344 / max(img.size)
        if scale < 1.0:
            small = img.resize((round(img.size[0] * scale),
                                round(img.size[1] * scale)))
            img_for_model = image_path.with_name("latest_small.png")
            small.save(img_for_model)
    except Exception:
        pass                          # full-size attempt beats no attempt
    try:
        import ollama
        resp = ollama.chat(model=model, options={"num_ctx": 8192}, messages=[{
            "role": "user",
            "content": ("Describe what is on this screen in two or three "
                        "spoken sentences, then read out any question or "
                        "prompt text visible. Be concise and factual. "
                        "No markdown."),
            "images": [str(img_for_model)],
        }])
        out = (resp["message"].get("content") or "").strip()
        if not out:
            raise registry.ToolError(f"{model} returned nothing")
        return out[:900]
    except registry.ToolError:
        raise
    except Exception as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise registry.ToolError(
                f"vision model {model!r} isn't pulled — run: ollama pull {model}") from e
        raise registry.ToolError(f"local vision failed: {type(e).__name__}: {msg[:120]}") from e


def _screen_capture() -> str:
    p = _take_screenshot()
    return f"Screenshot saved to {p}, sir."


def _screen_describe() -> str:
    """Capture + describe. LOCAL VLM first when configured (free, private,
    and actually working — the Gemini key has been dead since 2026-06, so
    trying it first just wasted a 503 round-trip per look). Gemini becomes
    the fallback for when its key works again."""
    p = _take_screenshot()
    errors = []
    if os.getenv("JARVIS_VISION_MODEL", "qwen2.5vl:7b").strip():
        try:
            return _ollama_describe(p)
        except registry.ToolError as e:
            errors.append(str(e))
    if config.GEMINI_API_KEY:
        try:
            return _gemini_describe(p)
        except registry.ToolError as e:
            errors.append(str(e))
    return ("I took the screenshot but couldn't read it, sir — my vision "
            f"models are unavailable. ({' | '.join(errors)})")


registry.register("screen_capture", _screen_capture,
                  description="Take a screenshot and save it.")
registry.register("screen_describe", _screen_describe,
                  description="Look at the user's screen: take a screenshot and "
                              "describe what is visible, including on-screen text.")
