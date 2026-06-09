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


def _take_screenshot() -> Path:
    """Capture the primary display and return the saved path."""
    out = _capture_path()
    try:
        import mss                          # pip install mss (preferred)
        import mss.tools
        with mss.mss() as sct:
            monitor = sct.monitors[1]       # primary monitor
            img = sct.grab(monitor)
            mss.tools.to_png(img.rgb, img.size, output=str(out))
    except ImportError:
        try:
            from PIL import ImageGrab        # pip install pillow (fallback)
            img = ImageGrab.grab()
            img.save(str(out))
        except ImportError as e:
            raise registry.ToolError(
                "screen_capture needs mss or Pillow (pip install mss pillow).") from e
    return out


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


def _screen_capture() -> str:
    p = _take_screenshot()
    return f"Screenshot saved to {p}, sir."


def _screen_describe() -> str:
    p = _take_screenshot()
    try:
        return _gemini_describe(p)
    except registry.ToolError as e:
        return f"I took a screenshot but couldn't describe it, sir. ({e})"


registry.register("screen_capture", _screen_capture,
                  description="Take a screenshot and save it.")
registry.register("screen_describe", _screen_describe,
                  description="Take a screenshot and describe it via Gemini Flash.")
