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
    def _launch():
        try:
            # channel="chrome" drives Neil's INSTALLED Chrome — no separate
            # Chromium download. Falls back to bundled chromium if absent.
            return _pw.chromium.launch_persistent_context(
                user_data_dir=config.BROWSER_PROFILE_DIR,
                channel="chrome", headless=config.BROWSER_HEADLESS)
        except Exception:
            return _pw.chromium.launch_persistent_context(
                user_data_dir=config.BROWSER_PROFILE_DIR,
                headless=config.BROWSER_HEADLESS)

    try:
        _pw = sync_playwright().start()
        try:
            _context = _launch()
        except Exception:
            # A crashed previous session can leave Chrome's Singleton* lock
            # files in the profile — launch fails until they're cleared.
            import glob as _glob
            import os as _os
            for f in _glob.glob(_os.path.join(
                    config.BROWSER_PROFILE_DIR, "Singleton*")):
                try:
                    _os.remove(f)
                except OSError:
                    pass
            _context = _launch()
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
    url = config.twitch_chat_url()
    if not url:
        # No real channel configured — fail honestly rather than opening the
        # old ".../CHANNEL/chat" placeholder (which loads nothing).
        raise registry.ToolError(
            "no Twitch channel configured, sir — set JARVIS_TWITCH_CHANNEL or "
            "TWITCH_CHAT_URL in .env")
    return _open_url(url)


# --- scripted page control (Phase 8 "act as me": search, click, type) --------

_SEARCH_URLS = {
    "youtube": "https://www.youtube.com/results?search_query={}",
    "google": "https://www.google.com/search?q={}",
    "amazon": "https://www.amazon.com/s?k={}",
    "reddit": "https://www.reddit.com/search/?q={}",
}

# Domain-aware "first result" selectors; generic fallback = first main link.
_FIRST_RESULT = {
    "youtube.com": "ytd-video-renderer a#video-title",
    "google.com": "div#search a:has(h3)",
    "amazon.com": "div[data-component-type='s-search-result'] h2 a",
    "reddit.com": "a[data-testid='post-title']",
}


def _web_search_site(site: str, query: str) -> str:
    """Navigate the controlled browser to a search ON a specific site."""
    import urllib.parse
    tmpl = _SEARCH_URLS.get(site.strip().lower())
    if tmpl is None:
        raise registry.ToolError(f"no site-search template for {site!r}")
    if not query.strip():
        raise registry.ToolError("web_search_site: empty query")
    with _lock:
        page = _ensure_page()
        page.goto(tmpl.format(urllib.parse.quote_plus(query.strip())),
                  wait_until="domcontentloaded")
    return f"Searched {site} for {query}"


def _web_click_first() -> str:
    """Click the first result on the current page (domain-aware selectors)."""
    with _lock:
        page = _ensure_page()
        host = (page.url.split("//")[-1].split("/")[0]).removeprefix("www.")
        sel = next((s for d, s in _FIRST_RESULT.items() if d in host),
                   "main a[href], a[href]")
        try:
            el = page.locator(sel).first
            el.wait_for(state="visible", timeout=8000)
            title = (el.inner_text(timeout=2000) or "").strip()[:60]
            el.click()
        except Exception as e:
            raise registry.ToolError(f"couldn't click the first result: {e}") from e
    return f"Opened the first result{': ' + title if title else ''}"


def _web_type(text: str) -> str:
    with _lock:
        page = _ensure_page()
        page.keyboard.type(text, delay=20)
    return f"Typed {text[:40]!r}"


def _web_press(key: str) -> str:
    with _lock:
        page = _ensure_page()
        page.keyboard.press(key.strip() or "Enter")
    return f"Pressed {key}"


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
registry.register("web_search_site", _web_search_site,
                  description="Search ON a site (youtube/google/amazon/reddit) in the controlled browser.")
registry.register("web_click_first", _web_click_first,
                  description="Click the first result on the current browser page.")
registry.register("web_type", _web_type, description="Type text into the controlled browser page.")
registry.register("web_press", _web_press, description="Press a key in the controlled browser page.")
