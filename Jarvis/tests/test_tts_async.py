"""
Edge-TTS async tests (Task 3). The edge fetch must run to completion whether or
not an event loop is already running in the thread — previously asyncio.run()
raised "cannot be called from a running event loop" every call and forced the
Kokoro fallback. The real edge_tts network fetch is monkeypatched. Run:
    python -m tests.test_tts_async
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice import tts


async def _fake_fetch(text):
    return b"FAKEMP3:" + text.encode()


def test_edge_fetch_no_running_loop():
    tts._edge_fetch = _fake_fetch
    out = tts._run_edge_fetch("hello sir")
    assert out == b"FAKEMP3:hello sir"
    print("ok  edge fetch works with no running loop (direct asyncio.run)")


def test_edge_fetch_inside_running_loop_does_not_raise():
    tts._edge_fetch = _fake_fetch

    async def _driver():
        # We ARE inside a running event loop here — the old asyncio.run() path
        # raised "cannot be called from a running event loop". The fix must not.
        return tts._run_edge_fetch("from inside a loop")

    out = asyncio.run(_driver())
    assert out == b"FAKEMP3:from inside a loop"
    print("ok  edge fetch inside a running loop -> no RuntimeError, returns audio")


def test_running_loop_path_raises_without_fix():
    # Demonstrates the bug the fix avoids: a bare asyncio.run() inside a running
    # loop raises RuntimeError. (Guards against a regression to the old code.)
    async def _driver():
        coro = _fake_fetch("x")
        try:
            asyncio.run(coro)
            return "no-error"
        except RuntimeError as e:
            coro.close()                          # avoid 'never awaited' warning
            return str(e)

    msg = asyncio.run(_driver())
    assert "running event loop" in msg, "sanity: bare asyncio.run should fail here"
    print("ok  sanity: bare asyncio.run in a loop raises (what the fix prevents)")


_TESTS = [
    test_edge_fetch_no_running_loop,
    test_edge_fetch_inside_running_loop_does_not_raise,
    test_running_loop_path_raises_without_fix,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} TTS-ASYNC TESTS PASSED")
