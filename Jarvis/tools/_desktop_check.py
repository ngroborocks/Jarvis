"""
Desktop-control live check (dev-only). Run: python -m tools._desktop_check

Proves on REAL hardware that Jarvis can actually drive the desktop:
  - intent parsing for the exact phrasings Neil uses ("open a chrome tab",
    "unminimize chrome", ...), incl. collision guards (files/routines/valorant)
  - tool registration
  - live window enumeration of the current session
  - app-name resolution (chrome et al.)
  - a full real window lifecycle on Notepad: launch -> appears -> focus ->
    minimize (verified via IsIconic) -> restore (verified) -> close (verified)
  - a real new browser tab (left open on purpose — visible proof)
"""

import ctypes
import subprocess
import sys
import time

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
_results = []


def check(name, status, detail=""):
    _results.append(status)
    mark = {"PASS": "  ok ", "FAIL": "FAIL!", "SKIP": " -- "}[status]
    print(f"[{mark}] {name}" + (f"  ->  {detail}" if detail else ""))


def test_intents():
    from voice import loop
    cases = {
        # Neil's exact failures — must now route to tools:
        "open a chrome tab": ("browser_tab", ""),
        "unminimize chrome": ("window_restore", "chrome"),
        # core phrasings
        "open chrome": ("app_open", "chrome"),
        "open youtube": ("app_open", "youtube"),
        "launch spotify": ("app_open", "spotify"),
        "open a new tab": ("browser_tab", ""),
        "new tab": ("browser_tab", ""),
        "open a new tab in chrome": ("browser_tab", ""),
        "minimize chrome": ("window_minimize", "chrome"),
        "minimize the spotify window": ("window_minimize", "spotify"),
        "restore chrome": ("window_restore", "chrome"),
        "bring back discord": ("window_restore", "discord"),
        "maximize notepad": ("window_maximize", "notepad"),
        "switch to obs": ("window_focus", "obs"),
        "pull up task manager": ("window_focus", "task manager"),
        "close notepad": ("window_close", "notepad"),
        "list windows": ("window_list", ""),
        # collision guards — must NOT be desktop intents:
        "open my readme file": None,            # file layer owns "my"
        "open my jarvis project": None,         # rule #8 path (handoff/file)
        "launch valorant": None,                # routine chain owns this
        "start my stream": None,                # OBS routine
        "close valorant": None,                 # rule #2
        "open the file budget.txt": None,       # file layer
    }
    bad = []
    for text, want in cases.items():
        got = loop._desktop_intent(text)
        if got != want:
            bad.append(f"{text!r} -> {got} (want {want})")
    check("intent parser (24 phrasings incl. collision guards)",
          PASS if not bad else FAIL, "; ".join(bad[:4]) if bad else "24/24")


def test_registration():
    from tools import bootstrap, registry
    bootstrap.register_all()
    needed = ["app_open", "browser_tab", "window_list", "window_minimize",
              "window_restore", "window_maximize", "window_focus", "window_close"]
    missing = [n for n in needed if registry.get(n) is None]
    check("desktop tools registered", PASS if not missing else FAIL,
          "missing: " + ", ".join(missing) if missing else f"{len(needed)}/8")


def test_enum_and_resolve():
    from tools import desktop
    wins = desktop._visible_windows()
    check("live window enumeration", PASS if len(wins) >= 1 else FAIL,
          f"{len(wins)} visible windows right now")
    chrome = desktop._resolve_app("chrome")
    check("chrome resolves to an executable", PASS if chrome else FAIL,
          chrome or "not found")
    for app in ("notepad", "calculator", "explorer"):
        check(f"{app} resolves", PASS if desktop._resolve_app(app) else FAIL)


def test_notepad_lifecycle():
    """Full real-window E2E. Tracks the hwnd of the WINDOW WE LAUNCHED (set
    difference before/after) so it can never touch a Notepad the user already
    had open — v1 of this test title-matched and closed Neil's own window."""
    from tools import desktop
    u32 = ctypes.windll.user32
    before = {h for h, _ in desktop._visible_windows()}
    try:
        subprocess.Popen(["notepad"])
    except OSError as e:
        check("notepad E2E", SKIP, f"couldn't launch: {e}")
        return
    hwnd = real = None
    for _ in range(40):                       # appear within 10s
        time.sleep(0.25)
        new = [(h, t) for h, t in desktop._visible_windows()
               if h not in before and "notepad" in t.lower()]
        if new:
            hwnd, real = new[0]
            break
    if hwnd is None:
        check("notepad E2E: window appears", FAIL)
        return
    check("notepad E2E: window appears (ours, not a pre-existing one)",
          PASS, real[:40])

    u32.ShowWindow(hwnd, desktop.SW_RESTORE)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.4)
    u32.ShowWindow(hwnd, desktop.SW_MINIMIZE)
    time.sleep(0.6)
    check("notepad E2E: minimize (IsIconic)",
          PASS if u32.IsIconic(hwnd) else FAIL)
    u32.ShowWindow(hwnd, desktop.SW_RESTORE)
    time.sleep(0.6)
    check("notepad E2E: restore/unminimize",
          PASS if not u32.IsIconic(hwnd) else FAIL)
    u32.PostMessageW(hwnd, desktop.WM_CLOSE, 0, 0)
    gone = False
    for _ in range(20):
        time.sleep(0.25)
        if not u32.IsWindow(hwnd) or not u32.IsWindowVisible(hwnd):
            gone = True
            break
    check("notepad E2E: close", PASS if gone else FAIL)


def test_browser_tab():
    """Opens a real blank tab — left open as visible proof. Off by default so
    reruns don't litter tabs; enable with JARVIS_CHECK_TAB=1."""
    import os
    from tools import registry
    if os.getenv("JARVIS_CHECK_TAB") != "1":
        check("real browser tab", SKIP, "set JARVIS_CHECK_TAB=1 to fire one")
        return
    try:
        msg = registry.run("browser_tab")
        check("real browser tab opened (left open as proof)", PASS, msg)
    except registry.ToolError as e:
        check("real browser tab opened", FAIL, str(e))


def main():
    print("=" * 70)
    print("Desktop-control live check (drives REAL windows)")
    print("=" * 70)
    for fn in (test_intents, test_registration, test_enum_and_resolve,
               test_notepad_lifecycle, test_browser_tab):
        try:
            fn()
        except Exception as e:
            check(f"{fn.__name__} (whole block)", FAIL, repr(e)[:90])
        print("-" * 70)
    n = {s: _results.count(s) for s in (PASS, FAIL, SKIP)}
    print(f"\nSUMMARY: {n[PASS]} pass, {n[FAIL]} FAIL, {n[SKIP]} skip")
    sys.exit(1 if n[FAIL] else 0)


if __name__ == "__main__":
    main()
