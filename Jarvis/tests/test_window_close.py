"""
window_close tool honesty: report what ACTUALLY happened, never a fixed
success. No matching window -> honest failure (not "Closed"); a match that goes
away -> success; a match that stays -> honest "couldn't close".
Run:  python -m tests.test_window_close
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import desktop, registry


class _U32Stub:
    """Stand-in for user32: records WM_CLOSE posts; IsWindow reflects whether the
    window is still 'alive' after the close."""
    def __init__(self, alive_after_close: bool):
        self._alive = alive_after_close
        self.posted = []

    def PostMessageW(self, hwnd, msg, w, l):
        self.posted.append((hwnd, msg))
        return 1

    def IsWindow(self, hwnd):
        return 1 if self._alive else 0


class _patch:
    """Swap desktop's window enumeration + user32 + verify timeout for a test."""
    def __init__(self, windows, alive_after_close=False, verify_s=0.3):
        self.windows = windows
        self.stub = _U32Stub(alive_after_close)
        self.verify_s = verify_s

    def __enter__(self):
        self._saved = (desktop._visible_windows, desktop._u32, desktop._CLOSE_VERIFY_S)
        desktop._visible_windows = lambda: list(self.windows)
        desktop._u32 = self.stub
        desktop._CLOSE_VERIFY_S = self.verify_s
        return self.stub

    def __exit__(self, *exc):
        desktop._visible_windows, desktop._u32, desktop._CLOSE_VERIFY_S = self._saved


def test_no_matching_window_is_honest_failure_not_closed():
    with _patch([(101, "Spotify"), (102, "Google Chrome")]):
        try:
            desktop._window_close("Valorant")
            assert False, "should have raised — no Valorant window was open"
        except registry.ToolError as e:
            msg = str(e).lower()
            assert "no valorant window open" in msg, msg
            assert "closed" not in msg, f"must NOT claim a close: {msg}"
    print("ok  no matching window -> honest 'no ... window open', never 'Closed'")


def test_matching_window_closed_reports_success_and_posts_wm_close():
    with _patch([(201, "Notepad")], alive_after_close=False) as stub:
        out = desktop._window_close("Notepad")
        assert out == "Closed the Notepad window, sir.", out
        assert stub.posted == [(201, desktop.WM_CLOSE)], stub.posted
    print("ok  a window that actually closes -> honest success")


def test_match_that_does_not_close_is_honest_failure():
    with _patch([(301, "Notepad")], alive_after_close=True, verify_s=0.2):
        try:
            desktop._window_close("Notepad")
            assert False, "should have raised — the window never closed"
        except registry.ToolError as e:
            msg = str(e).lower()
            assert "couldn't close" in msg or "could not close" in msg, msg
            assert "closed the" not in msg, f"must NOT claim success: {msg}"
    print("ok  a match that doesn't close -> honest 'couldn't close', not success")


def test_game_window_still_refused_rule_2():
    # Rule #2: a real Valorant window is refused, not closed.
    with _patch([(401, "VALORANT")]):
        try:
            desktop._window_close("Valorant")
            assert False, "should have refused a Valorant window"
        except registry.ToolError as e:
            assert "vanguard" in str(e).lower() or "won't touch" in str(e).lower(), str(e)
    print("ok  rule #2: a real Valorant window is still refused (not closed)")


_TESTS = [
    test_no_matching_window_is_honest_failure_not_closed,
    test_matching_window_closed_reports_success_and_posts_wm_close,
    test_match_that_does_not_close_is_honest_failure,
    test_game_window_still_refused_rule_2,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} WINDOW-CLOSE TESTS PASSED")
