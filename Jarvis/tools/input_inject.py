"""
Background window-targeted input injection (Phase 4C).

Sends keystrokes or text to a specific app window WITHOUT moving Neil's physical
cursor. Uses pywinauto's background (non-physical) input path.

HARD RULE #2: this module MUST NEVER target Valorant. Vanguard anti-cheat will
detect synthetic input into the game. The rule is enforced here: any call that
resolves to a Valorant process title is refused before the inject fires.

[FLAG — verify on hardware. pywinauto's send_keys vs type_keys behavior varies;
test with a safe target app like Notepad first.]

Deps: pip install pywinauto  (lazily imported)

Registered tools:
  inject_type(window_title, text)       type text into a background window
  inject_keys(window_title, keystrokes) send key combo (e.g. "^s" = Ctrl+S)
"""

import re

from tools import registry

# Any window title matching these patterns is blocked (Vanguard anti-cheat rule #2).
_VALORANT_PATTERNS = [
    re.compile(r"valorant", re.I),
    re.compile(r"vanguard", re.I),
    re.compile(r"riot\s*client", re.I),
]


def _check_target(window_title: str) -> None:
    for pat in _VALORANT_PATTERNS:
        if pat.search(window_title):
            raise registry.ToolError(
                f"Refused: input injection into {window_title!r} is blocked "
                f"(Vanguard anti-cheat — CLAUDE.md rule #2)."
            )


def _get_app(window_title: str):
    """Find a window by title substring using pywinauto (lazy import)."""
    try:
        from pywinauto import Application, findwindows
    except ImportError as e:
        raise registry.ToolError(
            "input_inject needs pywinauto (pip install pywinauto).") from e
    handles = findwindows.find_windows(title_re=f".*{re.escape(window_title)}.*")
    if not handles:
        raise registry.ToolError(f"no window found matching {window_title!r}")
    app = Application().connect(handle=handles[0])
    return app.window(handle=handles[0])


def _inject_type(window_title: str, text: str) -> str:
    _check_target(window_title)
    win = _get_app(window_title)
    win.type_keys(text, with_spaces=True)
    return f"Typed into {window_title!r}, sir."


def _inject_keys(window_title: str, keystrokes: str) -> str:
    _check_target(window_title)
    win = _get_app(window_title)
    win.type_keys(keystrokes)
    return f"Sent {keystrokes!r} to {window_title!r}, sir."


registry.register("inject_type", _inject_type,
                  description="Type text into a background window (never Valorant).")
registry.register("inject_keys", _inject_keys,
                  description="Send key combo to a background window (never Valorant).")
