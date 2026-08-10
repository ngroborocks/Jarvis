"""
Installed-apps index (Task 2).

Maps friendly spoken names -> real executable paths by scanning what the machine
actually has installed, so "Riot", "Riot Client", "Riot Games Launcher" resolve
to the real RiotClientServices.exe instead of failing or guessing:

  - Start Menu shortcuts (.lnk) in the per-user and all-users Programs folders,
    resolved to their target .exe via the shell (win32com).
  - Registry uninstall keys (HKLM/HKCU) — DisplayName + DisplayIcon/InstallLocation.
  - Windows "App Paths" (already used by tools/desktop._app_paths_lookup).

The index is built once and cached (refresh on demand). `resolve()` does fuzzy
matching and returns a (path, matched_label) only on a CONFIDENT match; a weak or
absent match returns None so the caller FAILS HONESTLY (Task 1) rather than
launching the wrong thing. Pure helpers (`_norm`, `_score`, `_best_match`) are
unit-tested with a synthetic index — no Windows calls in tests.

Read-only: this never launches anything; it only discovers paths.
"""

from __future__ import annotations

import difflib
import os
import re

_CACHE: dict[str, str] | None = None

# Generic app-name filler that must NOT drive a match — otherwise "riot games
# launcher" matches "epic games launcher" on the shared "games"/"launcher" and
# loses the distinctive brand token "riot". Dropping these lets the brand win.
_STOP = {"the", "a", "an", "app", "application", "games", "game", "launcher",
         "client", "studio", "player", "edition", "desktop", "beta", "setup",
         "installer", "update", "for", "windows"}


def _norm(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _tokens(s: str) -> set[str]:
    return {t for t in _norm(s).split() if t and t not in _STOP}


def _score(query: str, label: str) -> float:
    """0..1 similarity. Rewards exact/subset/substring/shared-brand-token."""
    q, l = _norm(query), _norm(label)
    if not q or not l:
        return 0.0
    if q == l:
        return 1.0
    qt, lt = _tokens(query), _tokens(label)
    score = difflib.SequenceMatcher(None, q, l).ratio()
    if qt and lt:
        inter = qt & lt
        union = qt | lt
        score = max(score, len(inter) / len(union))        # Jaccard
        if inter:
            score = max(score, 0.6 + 0.15 * len(inter))     # shared brand tokens
        if qt.issubset(lt) or lt.issubset(qt):
            score = max(score, 0.9)
    if q in l or l in q:
        score = max(score, 0.85)
    return min(score, 1.0)


def _best_match(name: str, index: dict[str, str], min_score: float = 0.7):
    """Return (path, label, score) for the best CONFIDENT match, else None."""
    best = None
    for label, path in index.items():
        s = _score(name, label)
        if s >= min_score and (best is None or s > best[2]):
            best = (path, label, s)
    return best


# --- machine scan (Windows) --------------------------------------------------
def _start_menu_dirs() -> list[str]:
    out = []
    pd = os.environ.get("ProgramData", "")
    ad = os.environ.get("APPDATA", "")
    if pd:
        out.append(os.path.join(pd, r"Microsoft\Windows\Start Menu\Programs"))
    if ad:
        out.append(os.path.join(ad, r"Microsoft\Windows\Start Menu\Programs"))
    return [d for d in out if os.path.isdir(d)]


def _resolve_lnk(path: str) -> str | None:
    try:
        import win32com.client
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass
        sc = win32com.client.Dispatch("WScript.Shell").CreateShortcut(path)
        target = (sc.Targetpath or "").strip()
        if target.lower().endswith(".exe") and os.path.exists(target):
            return target
    except Exception:
        return None
    return None


def _scan_start_menu(index: dict[str, str]) -> None:
    for root in _start_menu_dirs():
        for dirpath, _dirs, files in os.walk(root):
            for f in files:
                if not f.lower().endswith(".lnk"):
                    continue
                target = _resolve_lnk(os.path.join(dirpath, f))
                if target:
                    index.setdefault(_norm(os.path.splitext(f)[0]), target)


def _scan_uninstall(index: dict[str, str]) -> None:
    import winreg
    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    for hive, base in roots:
        try:
            key = winreg.OpenKey(hive, base)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    sub = winreg.EnumKey(key, i)
                    with winreg.OpenKey(key, sub) as k:
                        name = _read(k, "DisplayName")
                        if not name:
                            continue
                        exe = _exe_from_icon(_read(k, "DisplayIcon"))
                        if exe:
                            index.setdefault(_norm(name), exe)
                except OSError:
                    continue


def _read(k, value):
    import winreg
    try:
        return winreg.QueryValueEx(k, value)[0]
    except OSError:
        return None


def _exe_from_icon(icon: str | None) -> str | None:
    if not icon:
        return None
    path = icon.split(",")[0].strip().strip('"')
    if path.lower().endswith(".exe") and os.path.exists(path):
        return path
    return None


def build_index(refresh: bool = False) -> dict[str, str]:
    """Build (and cache) the friendly-name -> exe-path index. Best-effort: any
    scan failure leaves the rest intact."""
    global _CACHE
    if _CACHE is not None and not refresh:
        return _CACHE
    index: dict[str, str] = {}
    for scan in (_scan_start_menu, _scan_uninstall):
        try:
            scan(index)
        except Exception:
            continue
    _CACHE = index
    return index


def resolve(name: str, *, index: dict[str, str] | None = None,
            min_score: float = 0.7):
    """Resolve a spoken name to (exe_path, matched_label) on a confident match,
    else None. Pass `index` to avoid the machine scan (tests do)."""
    idx = index if index is not None else build_index()
    if not idx:
        return None
    m = _best_match(name, idx, min_score)
    if m is None:
        return None
    return (m[0], m[1])
