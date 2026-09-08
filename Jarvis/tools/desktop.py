"""
Desktop control (Phase 4D): open apps/sites, and manage real windows —
minimize, restore ("unminimize"), maximize, focus, close, list.

Window management is pure stdlib ctypes over user32 (EnumWindows/ShowWindow/
SetForegroundWindow/WM_CLOSE) — no extra package, works on every Windows box.
App launching resolves friendly names ("chrome", "spotify") against known
install paths, the App Paths registry, and PATH.

Safety:
  - Rule #8 guard on every launch command (can never target the Jarvis folder).
  - Rule #2: window CLOSE and any future input paths refuse Valorant/Vanguard
    windows (minimize/restore/focus are allowed — they send no input into the
    game). window_close sends WM_CLOSE (the polite X-button path, so apps can
    show their own save prompts); it never force-kills a process.

Registered tools:
  app_open(name_or_url)     open an app by friendly name, or a website
  browser_tab(url="")       new tab in the default browser
  window_list()             titles of visible top-level windows
  window_minimize(title)    window_restore(title)    window_maximize(title)
  window_focus(title)       window_close(title)
"""

import ctypes
import ctypes.wintypes as wt
import os
import re
import shutil
import subprocess
import webbrowser

from security.paths import check_command_safety
from tools import registry

_u32 = ctypes.windll.user32

SW_MINIMIZE, SW_RESTORE, SW_MAXIMIZE = 6, 9, 3
WM_CLOSE = 0x0010

# IsWindow(hwnd) -> is the handle still a live window? Used to VERIFY a close
# actually happened. argtypes so a 64-bit HWND isn't truncated to c_int.
_u32.IsWindow.argtypes = [wt.HWND]
_u32.IsWindow.restype = wt.BOOL
_CLOSE_VERIFY_S = 2.0           # how long to confirm a window actually went away

# Rule #2 (close/input only — never poke the game's lifecycle).
_GAME_BLOCK = re.compile(r"valorant|vanguard", re.I)

# Friendly app names -> candidate executable paths / PATH names.
_pf = os.environ.get("ProgramFiles", r"C:\Program Files")
_pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
_lad = os.environ.get("LOCALAPPDATA", "")
_APPS: dict[str, list[str]] = {
    "chrome": [rf"{_pf}\Google\Chrome\Application\chrome.exe",
               rf"{_pf86}\Google\Chrome\Application\chrome.exe", "chrome"],
    "edge": [rf"{_pf86}\Microsoft\Edge\Application\msedge.exe", "msedge"],
    "opera": [rf"{_lad}\Programs\Opera GX\launcher.exe",
              rf"{_lad}\Programs\Opera\launcher.exe", "opera"],
    "firefox": [rf"{_pf}\Mozilla Firefox\firefox.exe", "firefox"],
    "notepad": ["notepad"],
    "calculator": ["calc"],
    "explorer": ["explorer"],
    "file explorer": ["explorer"],
    "task manager": ["taskmgr"],
    "settings": ["start ms-settings:"],
    "terminal": ["wt", "powershell"],
    "powershell": ["powershell"],
    "spotify": [rf"{_lad}\Microsoft\WindowsApps\Spotify.exe",
                rf"{_lad}\Spotify\Spotify.exe", "spotify"],
    "discord": [rf"{_lad}\Discord\Update.exe --processStart Discord.exe",
                "discord"],
    "steam": [rf"{_pf86}\Steam\steam.exe", "steam"],
    "obs": [rf"{_pf}\obs-studio\bin\64bit\obs64.exe", "obs64"],
    "vs code": [rf"{_lad}\Programs\Microsoft VS Code\Code.exe", "code"],
    "code": [rf"{_lad}\Programs\Microsoft VS Code\Code.exe", "code"],
    "vscode": [rf"{_lad}\Programs\Microsoft VS Code\Code.exe", "code"],
    "word": ["winword"], "excel": ["excel"],
    "ollama": [rf"{_lad}\Programs\Ollama\ollama app.exe"],
}

# Built-in web knowledge by category, so common requests never need teaching
# or a web lookup. (grok.AI is a PARKED domain — the real one is grok.com.)
_SITES = {
    # productivity
    "gmail": "https://mail.google.com", "email": "https://mail.google.com",
    "mail": "https://mail.google.com", "inbox": "https://mail.google.com",
    "calendar": "https://calendar.google.com",
    "google calendar": "https://calendar.google.com",
    "drive": "https://drive.google.com", "docs": "https://docs.google.com",
    "sheets": "https://sheets.google.com", "slides": "https://slides.google.com",
    "notion": "https://notion.so", "maps": "https://maps.google.com",
    "google": "https://google.com", "amazon": "https://amazon.com",
    "outlook": "https://outlook.live.com", "linkedin": "https://linkedin.com",
    "canva": "https://canva.com", "figma": "https://figma.com",
    # AI
    "claude": "https://claude.ai", "chatgpt": "https://chat.openai.com",
    "grok": "https://grok.com", "gemini": "https://gemini.google.com",
    "perplexity": "https://perplexity.ai",
    # programming
    "github": "https://github.com", "stack overflow": "https://stackoverflow.com",
    "stackoverflow": "https://stackoverflow.com",
    "leetcode": "https://leetcode.com", "hugging face": "https://huggingface.co",
    "huggingface": "https://huggingface.co", "vercel": "https://vercel.com",
    "firebase": "https://console.firebase.google.com",
    "cloud console": "https://console.cloud.google.com",
    # gaming
    "twitch": "https://twitch.tv", "steam store": "https://store.steampowered.com",
    "epic games": "https://store.epicgames.com", "op gg": "https://op.gg",
    "tracker": "https://tracker.gg", "chess": "https://chess.com",
    # media / social
    "youtube": "https://youtube.com", "youtube music": "https://music.youtube.com",
    "netflix": "https://netflix.com", "reddit": "https://reddit.com",
    "twitter": "https://x.com", "x": "https://x.com",
    "instagram": "https://instagram.com", "tiktok": "https://tiktok.com",
    "whatsapp": "https://web.whatsapp.com", "spotify web": "https://open.spotify.com",
}

# Site-specific search URLs: "search youtube for lofi" must search ON
# YouTube, not Google-search the words ("it couldn't do that" — Neil).
_SITE_SEARCH = {
    "youtube": "https://www.youtube.com/results?search_query={}",
    "amazon": "https://www.amazon.com/s?k={}",
    "google": "https://www.google.com/search?q={}",
    "reddit": "https://www.reddit.com/search/?q={}",
    "github": "https://github.com/search?q={}",
    "twitch": "https://www.twitch.tv/search?term={}",
    "spotify": "https://open.spotify.com/search/{}",
    "maps": "https://www.google.com/maps/search/{}",
}

# Domains that are ENCYCLOPEDIAS, not destinations — a navigation lookup that
# lands here is wrong ("open my calendar" once opened a Wikipedia article).
_NO_NAV_DOMAINS = ("wikipedia.org", "fandom.com", "wiktionary.org",
                   "britannica.com", "merriam-webster.com")


def _site_lookup(name: str) -> str | None:
    """Find the REAL homepage for a site name via DuckDuckGo's instant-answer
    API — used so 'open <site>' navigates by knowledge, not by guessing
    https://<name> (which lands on parked domains). One keyless lookup in
    direct service of an explicit 'open X' command."""
    import json
    import urllib.parse
    import urllib.request
    try:
        u = "https://api.duckduckgo.com/?" + urllib.parse.urlencode(
            {"q": name + " official site", "format": "json", "no_html": "1",
             "skip_disambig": "1"})
        req = urllib.request.Request(u, headers={"User-Agent": "Jarvis/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", "ignore"))
        # Results[0].FirstURL is the OFFICIAL-site slot; AbstractURL is the
        # encyclopedia slot and only acceptable when it isn't a wiki.
        for cand in ((data.get("Results") or [{}])[0].get("FirstURL"),
                     data.get("AbstractURL")):
            if cand and cand.startswith("http") and not any(
                    d in cand.lower() for d in _NO_NAV_DOMAINS):
                return cand
    except Exception:
        pass
    return None


# --------------------------------------------------------------------------- #
# Window enumeration / control (ctypes)                                        #
# --------------------------------------------------------------------------- #

def _visible_windows() -> list[tuple[int, str]]:
    """[(hwnd, title), ...] for visible, titled top-level windows."""
    out: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _cb(hwnd, _):
        if _u32.IsWindowVisible(hwnd):
            n = _u32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                _u32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value.strip():
                    out.append((hwnd, buf.value))
        return True

    _u32.EnumWindows(_cb, 0)
    return out


def _find_window(title: str) -> tuple[int, str]:
    """Best visible window whose title contains `title` (case-insensitive)."""
    t = title.strip().lower()
    if not t:
        raise registry.ToolError("window: empty title")
    wins = _visible_windows()
    matches = [(h, ti) for h, ti in wins if t in ti.lower()]
    if not matches:
        raise registry.ToolError(f"no window matching {title!r} is open")
    # Prefer the shortest matching title (usually the main app window).
    matches.sort(key=lambda m: len(m[1]))
    return matches[0]


def _show(title: str, cmd: int, verb: str) -> str:
    hwnd, real = _find_window(title)
    _u32.ShowWindow(hwnd, cmd)
    if cmd in (SW_RESTORE, SW_MAXIMIZE):
        _u32.SetForegroundWindow(hwnd)
    return f"{verb} {real[:60]!r}, sir."


def _window_list() -> str:
    titles = sorted({ti[:48] for _, ti in _visible_windows()})
    if not titles:
        return "I don't see any open windows, sir."
    head = titles[:10]
    more = f" and {len(titles) - 10} more" if len(titles) > 10 else ""
    return f"Open windows, sir: {'; '.join(head)}{more}."


def _window_minimize(title: str) -> str:
    return _show(title, SW_MINIMIZE, "Minimized")


def _window_restore(title: str) -> str:
    return _show(title, SW_RESTORE, "Restored")


def _window_maximize(title: str) -> str:
    return _show(title, SW_MAXIMIZE, "Maximized")


def _window_focus(title: str) -> str:
    hwnd, real = _find_window(title)
    _u32.ShowWindow(hwnd, SW_RESTORE)
    _u32.SetForegroundWindow(hwnd)
    return f"Focused {real[:60]!r}, sir."


def _window_close(title: str) -> str:
    """Close the matching window — but only CLAIM a close that ACTUALLY happened.
    No matching window -> honest 'no window open' failure (never a fake 'Closed');
    a match that doesn't go away in the verify window -> honest 'couldn't close'."""
    import time
    t = title.strip()
    if not t:
        raise registry.ToolError("window: empty title")
    # Match a real, currently-open window BEFORE claiming anything happened.
    matches = [(h, ti) for h, ti in _visible_windows() if t.lower() in ti.lower()]
    if not matches:
        # Nothing matched -> nothing closed. Honest failure, never a fake success.
        raise registry.ToolError(f"There was no {t} window open to close, sir.")
    matches.sort(key=lambda m: len(m[1]))          # main window = shortest title
    hwnd, real = matches[0]
    if _GAME_BLOCK.search(real):
        raise registry.ToolError(
            f"Refused: I won't touch {real!r} (Vanguard — rule #2).")
    _u32.PostMessageW(hwnd, WM_CLOSE, 0, 0)        # polite close; the app may prompt
    # WM_CLOSE is async and an app can prompt or ignore it — VERIFY the window
    # actually went away before reporting success, else say so honestly.
    _vsw = _verify_sw()
    deadline = time.time() + _CLOSE_VERIFY_S
    while time.time() < deadline:
        if not _u32.IsWindow(hwnd):
            _trace_verify("window", f"{real[:60]!r} is gone", True,
                          "IsWindow(hwnd) went false within the verify window",
                          ms=_vsw())
            return f"Closed the {t} window, sir."
        time.sleep(0.1)
    _trace_verify("window", f"{real[:60]!r} is gone", False,
                  f"handle still live after {_CLOSE_VERIFY_S}s — the app "
                  f"ignored WM_CLOSE or is prompting", ms=_vsw())
    raise registry.ToolError(f"I couldn't close the {t} window, sir.")


# --------------------------------------------------------------------------- #
# App / site launching                                                          #
# --------------------------------------------------------------------------- #

def _app_paths_lookup(exe: str) -> str | None:
    """Windows 'App Paths' registry — how the shell itself resolves `chrome` →
    chrome.exe regardless of install location."""
    import winreg
    name = exe if exe.lower().endswith(".exe") else f"{exe}.exe"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(
                    root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion"
                          rf"\App Paths\{name}") as k:
                v = (winreg.QueryValue(k, None) or "").strip().strip('"')
                if v and os.path.exists(v):
                    return v
        except OSError:
            continue
    return None


def _resolve_app(name: str) -> str | None:
    """Resolve a friendly app name to something launchable, or None.
    NOTE: full paths are checked with os.path.exists on the WHOLE string —
    splitting on spaces broke every app under 'Program Files'."""
    key = name.strip().lower()
    for cand in _APPS.get(key, []):
        if cand.startswith("start "):
            return cand
        if os.path.exists(cand):                  # full path (may contain spaces)
            return cand
        head = cand.split()[0]                    # "exe --args" form
        if os.path.exists(head) or shutil.which(head):
            return cand
    # Shell App Paths registry: resolves bare exe names like the Run dialog.
    found = _app_paths_lookup(key.replace(" ", ""))
    if found:
        return found
    # Installed-apps index (Task 2): fuzzy-match the spoken name to a REAL .exe
    # discovered from Start Menu shortcuts + the registry. Confident match only;
    # otherwise None, so app_open fails honestly instead of guessing.
    try:
        from tools import appindex
        hit = appindex.resolve(name)
        if hit and os.path.exists(hit[0]):
            return hit[0]
    except Exception:
        pass
    return None


def _verify_sw():
    """Stopwatch for the verify step; a no-op stub when dtrace is unavailable."""
    try:
        from dispatch import dtrace
        return dtrace.stopwatch()
    except Exception:
        return lambda: None


def _trace_verify(kind, expected, match, because, ms=None) -> None:
    """Record what a verifier ACTUALLY observed, structurally (H10).

    Phase 0 only OBSERVES — it does not change what these verifiers return or
    what Jarvis speaks. `match` is tri-state on purpose: True / False /
    None-means-unverifiable, which is the distinction the existing prose replies
    already make but that nothing downstream could branch on. Turning this into
    a real screen_verify(expected) -> {..., match} contract is Phase 4.1 of
    V6_PLAN.md, deliberately not done here."""
    try:
        from dispatch import dtrace
        dtrace.annotate_step(verified={"kind": kind, "expected": expected,
                                       "match": match, "because": because,
                                       "ms": ms})
    except Exception:
        pass


def _verify_launched(cmd: str):
    """Best-effort post-launch verification (Task 3): did a process for `cmd`
    actually appear shortly after we started it? Returns True/False, or None when
    verification is unavailable/disabled — the caller then falls back to Task-1
    honest reporting rather than upgrading to a confident success. Bounded by a
    short timeout so it never stalls a turn. Only ever DOWNGRADES a claim; a real
    launch (resolved target + successful Popen) is never reported as a failure.

    NOTE: this is process-based verification, appropriate for "did the app
    launch". The broader screen/vision VERIFY step (qwen2.5vl) for arbitrary
    on-screen results is unwired and intentionally left — see BUILD_REPORT."""
    if os.getenv("JARVIS_LAUNCH_VERIFY", "on").strip().lower() in (
            "off", "0", "no", "false"):
        return None
    target = cmd if os.path.exists(cmd) else cmd.split()[0]
    base = os.path.splitext(os.path.basename(target))[0].lower()
    if not base:
        return None
    try:
        import time
        import psutil
    except Exception:
        return None
    deadline = time.time() + float(os.getenv("JARVIS_LAUNCH_VERIFY_TIMEOUT", "1.5"))
    while time.time() < deadline:
        for p in psutil.process_iter(["name"]):
            try:
                pn = os.path.splitext(p.info["name"] or "")[0].lower()
                if pn == base or (len(base) >= 4 and base in pn):
                    return True
            except Exception:
                continue
        time.sleep(0.3)
    return False


# A bare "word.tld" that should be treated as a website (not an app name). The
# TLD allowlist keeps non-domains like "node.js" / "vs.code" out (".js"/".code"
# aren't TLDs) — common real TLDs only, optional path. Schemes/www handled above.
_DOMAIN_RE = re.compile(
    r"^[a-z0-9-]+(?:\.[a-z0-9-]+)*"
    r"\.(?:com|org|net|io|dev|ai|co|gov|edu|app|gg|tv|me|xyz|uk|ca|store)"
    r"(?:/\S*)?$", re.I)


def _app_open(name: str) -> str:
    """Open an app by friendly name, a website by name, or a raw URL."""
    if not name or not name.strip():
        raise registry.ToolError("app_open: what should I open?")
    q = name.strip().rstrip(".?!,").lower()

    # URLs / known sites -> default browser. Only treat a bare dotted word as a
    # URL when it ends in a real TLD — otherwise "node.js" / "vs.code" wrongly
    # navigated to https://node.js instead of resolving the app.
    first = q.split()[0]
    looks_urlish = q.startswith(("http://", "https://", "www.")) or bool(
        _DOMAIN_RE.match(first))
    if looks_urlish:
        url = q if q.startswith("http") else f"https://{q}"
        webbrowser.open_new_tab(url)
        return f"Opening {q}, sir."
    if q in _SITES:
        webbrowser.open_new_tab(_SITES[q])
        return f"Opening {q}, sir."
    # "youtube lofi beats" — site name + query -> search ON that site.
    first, _, rest = q.partition(" ")
    if first in _SITE_SEARCH and rest:
        import urllib.parse
        webbrowser.open_new_tab(
            _SITE_SEARCH[first].format(urllib.parse.quote_plus(rest)))
        return f"Searching {first} for {rest}, sir."

    cmd = _resolve_app(q)
    if cmd is None:
        # Not a resolvable installed app. Try the REAL website for the name; if
        # that fails too, FAIL HONESTLY. We never fake success with a blind
        # `start "<name>"` (which "succeeds" even when nothing is installed) —
        # that was the source of "Opening X, sir." for apps that don't exist.
        url = _site_lookup(q)
        if url:
            webbrowser.open_new_tab(url)
            return f"Opening the {q} website, sir."
        raise registry.ToolError(
            f"I couldn't find an app called {q!r} installed on this machine, sir.")
    check_command_safety(cmd)
    # Only reachable when _resolve_app found a REAL target (a path that exists,
    # an exe on PATH, or an App Paths entry) — so the launch claim is truthful.
    shell_launch = cmd.startswith("start ")
    try:
        if shell_launch:
            subprocess.Popen(cmd, shell=True)
        elif os.path.exists(cmd):                 # full path, spaces and all
            subprocess.Popen([cmd], close_fds=True)
        else:
            import shlex
            subprocess.Popen(shlex.split(cmd, posix=False), close_fds=True)
    except OSError as e:
        raise registry.ToolError(f"I couldn't open {q!r}, sir: {e}") from e
    # A `start ...` shell launch always "succeeds" at the Popen level regardless
    # of whether the target exists, so it is UNVERIFIABLE — say so honestly
    # rather than claiming a confident success.
    if shell_launch:
        _trace_verify("process", f"{q} launches", None,
                      "shell `start` always succeeds at the Popen level — "
                      "unverifiable by construction")
        return f"I tried to open {q}, sir, though I couldn't confirm it opened."
    # Task 3: where verification is available, the success claim depends on it;
    # where it isn't (None), fall back to the honest "we launched a real target".
    _vsw = _verify_sw()
    verified = _verify_launched(cmd)
    _trace_verify("process", f"{q} process appears", verified,
                  ("psutil saw a matching process" if verified is True else
                   "psutil saw no matching process within the timeout"
                   if verified is False else
                   "verification unavailable or disabled "
                   "(JARVIS_LAUNCH_VERIFY / psutil missing)"), ms=_vsw())
    if verified is False:
        return f"I started {q}, sir, but couldn't confirm its window opened."
    return f"Opening {q}, sir."


def _default_browser_exe() -> str | None:
    """Resolve the user's DEFAULT browser exe via the shell's https handler.
    Needed because `about:blank` through the shell has no protocol handler on
    Windows (it pops 'Get an app to open this about link')."""
    import winreg
    progid_to_app = {"chromehtml": "chrome", "msedgehtm": "edge",
                     "operagx": "opera", "operastable": "opera",
                     "firefoxurl": "firefox"}
    try:
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\Shell\Associations"
                r"\UrlAssociations\https\UserChoice") as k:
            progid = (winreg.QueryValueEx(k, "ProgId")[0] or "").lower()
    except OSError:
        return None
    for frag, app in progid_to_app.items():
        if frag in progid:
            cand = _resolve_app(app)
            if cand and os.path.exists(cand):
                return cand
    return None


def _browser_tab(url: str = "") -> str:
    """New tab in the default browser (blank page if no url given)."""
    target = url.strip()
    if target and target != "about:blank":
        if not target.startswith("http"):
            import urllib.parse
            low = target.lower()
            # "youtube lofi beats" -> search ON YouTube (site-specific search)
            first, _, rest = low.partition(" ")
            if first in _SITE_SEARCH and rest:
                target = _SITE_SEARCH[first].format(urllib.parse.quote_plus(rest))
            elif low in _SITES:
                target = _SITES[low]
            elif "." in low.split()[0] and " " not in low:
                target = f"https://{target}"
            else:
                # search terms ("bananas", "spacex ipo news") -> results tab
                target = ("https://www.google.com/search?q="
                          + urllib.parse.quote_plus(target))
        try:
            webbrowser.open_new_tab(target)      # http(s): shell handles fine
        except Exception as e:
            raise registry.ToolError(f"couldn't open a tab: {e}") from e
        return f"Opened {target} in a new tab, sir."

    # Blank tab: NEVER hand `about:blank` to the shell — drive the browser exe.
    exe = _default_browser_exe()
    if exe:
        try:
            subprocess.Popen([exe, "about:blank"], close_fds=True)
            return "New tab open, sir."
        except OSError:
            pass
    try:
        webbrowser.open_new_tab("https://www.google.com")   # graceful fallback
        return "New tab open, sir."
    except Exception as e:
        raise registry.ToolError(f"couldn't open a tab: {e}") from e


_BROWSER_NAMES = ("chrome", "edge", "opera", "firefox", "brave")


def _tab_close() -> str:
    """Close the active tab of the frontmost browser window: focus it, then a
    real Ctrl+W keystroke — exactly what Neil would press."""
    wins = _visible_windows()
    target = None
    for h, t in wins:
        if any(b in t.lower() for b in _BROWSER_NAMES):
            target = (h, t)
            break
    if target is None:
        raise registry.ToolError("no browser window is open")
    hwnd, title = target
    _u32.ShowWindow(hwnd, SW_RESTORE)
    _u32.SetForegroundWindow(hwnd)
    try:
        import keyboard                       # already a core dependency
        import time as _t
        _t.sleep(0.25)                        # let focus land first
        keyboard.send("ctrl+w")
    except Exception as e:
        raise registry.ToolError(f"couldn't send Ctrl+W: {e}") from e
    return "Tab closed, sir."


registry.register("tab_close", _tab_close,
                  description="Close the current tab in the frontmost browser (Ctrl+W).")
registry.register("app_open", _app_open,
                  description="Open an application or website by name.")
registry.register("browser_tab", _browser_tab,
                  description="Open a new browser tab (optionally at a URL).")
registry.register("window_list", _window_list,
                  description="List visible window titles.")
registry.register("window_minimize", _window_minimize,
                  description="Minimize the window matching a title.")
registry.register("window_restore", _window_restore,
                  description="Restore/unminimize the window matching a title.")
registry.register("window_maximize", _window_maximize,
                  description="Maximize the window matching a title.")
registry.register("window_focus", _window_focus,
                  description="Bring the window matching a title to the front.")
registry.register("window_close", _window_close,
                  description="Politely close the window matching a title (WM_CLOSE).")
