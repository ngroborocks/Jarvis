"""
TASK 3: over-eager search routing must not invent a URL/term and attempt it.
When the browser_tab url has no basis in the user's actual words, the agent must
NOT open a tab — it declines honestly. When the url IS in the user's words, it
opens normally. Run:  python -m tests.test_browser_tab_invent
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain import agent
from tools import registry, bootstrap

bootstrap.register_all()        # so registry.get('browser_tab') resolves


def _spy_registry():
    """Replace registry.run with a recorder; returns (calls, restore)."""
    calls = []
    real = registry.run

    def fake(name, *a, **k):
        calls.append((name, a, k))
        return f"ran {name}"
    registry.run = fake
    return calls, (lambda: setattr(registry, "run", real))


def test_invented_url_is_not_opened_and_reply_is_honest():
    # "run the internet speed test" -> model invents url='speedtest' (not a literal
    # word in the user's text). Must NOT open a tab; must decline honestly.
    calls, restore = _spy_registry()
    try:
        out = agent._execute("browser_tab", {"url": "speedtest"},
                             user_text="run the internet speed test")
    finally:
        restore()
    assert not any(c[0] == "browser_tab" for c in calls), \
        f"must NOT open an invented url, but ran: {calls}"
    low = out.lower()
    assert "opened" not in low and "opening" not in low, f"no fake progress: {out!r}"
    assert "(" != out[:1], f"not a cryptic control string: {out!r}"
    assert "site" in low, f"should offer to open a real site: {out!r}"
    print("ok  invented url -> no browser_tab, honest decline (no 'opened'/control string)")


def test_user_provided_terms_still_open():
    # The url overlaps the user's words ("youtube") -> browser_tab IS called.
    calls, restore = _spy_registry()
    try:
        agent._execute("browser_tab", {"url": "youtube lofi beats"},
                       user_text="open youtube lofi beats")
    finally:
        restore()
    assert any(c[0] == "browser_tab" for c in calls), \
        f"a user-provided site must still open, calls: {calls}"
    print("ok  a user-provided site still opens (no over-blocking)")


_TESTS = [
    test_invented_url_is_not_opened_and_reply_is_honest,
    test_user_provided_terms_still_open,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} BROWSER-TAB-INVENT TESTS PASSED")
