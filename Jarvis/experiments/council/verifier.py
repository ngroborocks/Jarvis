"""
Mechanical Verifier — the linchpin. Where a REAL mechanical check exists it
returns ground truth; where none is possible it returns verifiable=False and
passed=None. It NEVER guesses a pass.

A check is a dict, e.g.:
  {"type": "file_exists",      "path": "C:/.../out.txt"}
  {"type": "process_running",  "name": "notepad"}
  {"type": "window_title",     "contains": "Notepad"}
  {"type": "tool",             "name": "<registered tool>", "args": [...]}

The "tool" type reuses the EXISTING honesty gate (dispatch.honesty) for the
underlying truth: a tool that succeeds -> passed True, fails -> passed False, and
an "unconfirmed" tool result -> verifiable False (it could not be mechanically
proven). Any unknown/blank check -> verifiable False.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class VerifyResult:
    verifiable: bool          # was a real mechanical check possible?
    passed: "bool | None"     # ground-truth result, or None when not verifiable
    detail: str               # human-readable explanation

    def as_dict(self) -> dict:
        return {"verifiable": self.verifiable, "passed": self.passed,
                "detail": self.detail}


def _check_file(path: str) -> VerifyResult:
    if not path:
        return VerifyResult(False, None, "no path given for file check")
    exists = Path(path).exists()
    return VerifyResult(True, exists,
                        f"path {path!r} {'exists' if exists else 'does not exist'}")


def _check_process(name: str) -> VerifyResult:
    if not name:
        return VerifyResult(False, None, "no name given for process check")
    try:
        import psutil
    except Exception:
        return VerifyResult(False, None,
                            "psutil unavailable — cannot verify a running process")
    needle = name.lower()
    for proc in psutil.process_iter(["name"]):
        try:
            pn = (proc.info.get("name") or "")
        except Exception:
            continue
        if needle in pn.lower():
            return VerifyResult(True, True, f"process matching {name!r} is running ({pn})")
    return VerifyResult(True, False, f"no running process matches {name!r}")


def _check_window_title(contains: str) -> VerifyResult:
    if not contains:
        return VerifyResult(False, None, "no substring given for window check")
    titles: "list[str] | None" = None
    try:                                              # preferred backend
        import pygetwindow as gw
        titles = [w.title for w in gw.getAllWindows() if getattr(w, "title", "")]
    except Exception:
        try:                                          # win32 fallback
            import win32gui
            collected: list[str] = []

            def _cb(handle, _):
                if win32gui.IsWindowVisible(handle):
                    text = win32gui.GetWindowText(handle)
                    if text:
                        collected.append(text)

            win32gui.EnumWindows(_cb, None)
            titles = collected
        except Exception:
            titles = None
    if titles is None:
        return VerifyResult(False, None,
                            "no window-enumeration backend (pygetwindow/win32gui)")
    hit = any(contains.lower() in t.lower() for t in titles)
    return VerifyResult(True, hit,
                        f"window title containing {contains!r}: "
                        f"{'found' if hit else 'not found'} among {len(titles)} windows")


def _check_tool(name: str, args) -> VerifyResult:
    """Reuse the existing honesty gate for ground truth on a registered tool."""
    if not name:
        return VerifyResult(False, None, "no tool name given")
    try:
        from dispatch import honesty
    except Exception as e:
        return VerifyResult(False, None, f"honesty gate unavailable: {e}")
    out = honesty.run_tool_honestly(name, *(args or []))
    if out.verdict == honesty.SUCCESS:
        return VerifyResult(True, True, out.message)
    if out.verdict == honesty.FAILURE:
        return VerifyResult(True, False, out.message)
    # UNCONFIRMED: the tool itself couldn't prove it -> not mechanically verifiable
    return VerifyResult(False, None, out.message)


class MechanicalVerifier:
    """Dispatches a check dict to the matching real check. Unknown/blank/None ->
    verifiable=False (never a guessed pass)."""

    def verify(self, check) -> VerifyResult:
        if not isinstance(check, dict):
            return VerifyResult(False, None, "no mechanical check specified")
        ctype = str(check.get("type", "")).strip().lower()
        if ctype in ("file_exists", "file_created"):
            return _check_file(str(check.get("path", "")))
        if ctype in ("process_running", "process"):
            return _check_process(str(check.get("name", "")))
        if ctype in ("window_title", "window"):
            return _check_window_title(str(check.get("contains")
                                           or check.get("title") or ""))
        if ctype == "tool":
            return _check_tool(str(check.get("name", "")), check.get("args"))
        return VerifyResult(False, None,
                            f"no mechanical check available for type {ctype!r}")
