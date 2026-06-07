"""
Browser control via Playwright (Phase 3B).

ISOLATED EXTERNAL SERVICE (CLAUDE.md rule #4). Drives a real Chromium window with
a PERSISTENT profile (so a Twitch/Google login survives between launches). The
profile dir lives outside the Jarvis folder (rule #8 — see tools/config.py).

Playwright is imported lazily on first use. If it isn't installed, open_url falls
back to the stdlib `webbrowser` so "open my Twitch chat" still works (without the
scripted-control features). Install with:
    pip install playwright  &&  playwright install chromium
[FLAG — verify on hardware.]

A single module-global browser context is reused across calls and held open
(Playwright's sync API is not thread-safe; all calls here run on the voice loop's
turn thread, one at a time).

Registered tools:
  open_url(url)         — open/navigate a tab to url
  open_twitch_chat()    — open the configured Twitch chat popout
"""

import threading
import webbrowser

from tools import config, registry

_lock = threading.Lock()
_pw = None          # the started Playwright object
_context = None     # persistent browser context
_page = None        # current page


def _ensure_page():
    """Start Playwright + a persistent Chromium context on first use (lazy)."""
    global _pw, _context, _page
    if _page is not None:
        return _page
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise registry.ToolError("playwright-not-installed") from e
    try:
        _pw = sync_playwright().start()
        _context = _pw.chromium.launch_persistent_context(
            user_data_dir=config.BROWSER_PROFILE_DIR,
            headless=config.BROWSER_HEADLESS,
        )
        _page = _context.pages[0] if _context.pages else _context.new_page()
    except Exception as e:
        raise registry.ToolError(f"browser launch failed: {e}") from e
    return _page


def _open_url(url: str) -> str:
    if not url or not url.strip():
        raise registry.ToolError("open_url: empty url")
    with _lock:
        try:
            page = _ensure_page()
        except registry.ToolError as e:
            if str(e) == "playwright-not-installed":
                # Graceful fallback: open in the default browser, no scripted control.
                webbrowser.open(url)
                return f"Opened {url} (default browser; install Playwright for control)"
            raise
        page.goto(url)
        return f"Opened {url}"


def _open_twitch_chat() -> str:
    return _open_url(config.TWITCH_CHAT_URL)


def shutdown() -> None:
    """Close the browser context cleanly (called on supervisor exit if needed)."""
    global _pw, _context, _page
    with _lock:
        try:
            if _context is not None:
                _context.close()
            if _pw is not None:
                _pw.stop()
        except Exception:
            pass
        _pw = _context = _page = None


registry.register("open_url", _open_url, description="Open or navigate the browser to a URL.")
registry.register("open_twitch_chat", _open_twitch_chat,
                  description="Open the configured Twitch chat popout.")
