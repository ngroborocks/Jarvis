"""skillcache.adapt — constrained arg adaptation + hard validation.

The model call is injected (chat_fn); the registry name set is stubbed so the
test is hermetic. Core invariant: any drift in tool names/count -> None (discard,
fall through to normal reasoning).

Run: python -m tests.test_skillcache_adapt
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from skillcache import adapt

_ORIG_REG = adapt._registered_names
CACHED = [{"name": "app_open", "args": {"name": "OBS"}}]


def _chat_returning(payload):
    """A fake chat_fn that returns `payload` as the model 'content'."""
    def _fn(model, messages):
        return payload if isinstance(payload, str) else json.dumps(payload)
    return _fn


def test_valid_adaptation_passes():
    adapt._registered_names = lambda: {"app_open"}
    try:
        out = adapt.adapt(
            CACHED, "open spotify",
            chat_fn=_chat_returning({"calls": [
                {"name": "app_open", "args": {"name": "Spotify"}}]}))
        assert out == [{"name": "app_open", "args": {"name": "Spotify"}}], out
    finally:
        adapt._registered_names = _ORIG_REG
    print("ok valid_adaptation_passes")


def test_tool_name_drift_rejected():
    adapt._registered_names = lambda: {"app_open", "file_open"}
    try:
        out = adapt.adapt(
            CACHED, "open my file",
            chat_fn=_chat_returning({"calls": [
                {"name": "file_open", "args": {"path": "x"}}]}))
        assert out is None, "name drift must be discarded"
    finally:
        adapt._registered_names = _ORIG_REG
    print("ok tool_name_drift_rejected")


def test_call_count_drift_rejected():
    adapt._registered_names = lambda: {"app_open"}
    try:
        out = adapt.adapt(
            CACHED, "open two things",
            chat_fn=_chat_returning({"calls": [
                {"name": "app_open", "args": {"name": "A"}},
                {"name": "app_open", "args": {"name": "B"}}]}))
        assert out is None, "count drift must be discarded"
    finally:
        adapt._registered_names = _ORIG_REG
    print("ok call_count_drift_rejected")


def test_unregistered_tool_rejected():
    # names match cached sequence, but the tool isn't real -> reject
    cached = [{"name": "ghost_tool", "args": {}}]
    adapt._registered_names = lambda: {"app_open"}
    try:
        out = adapt.adapt(
            cached, "do the ghost thing",
            chat_fn=_chat_returning({"calls": [{"name": "ghost_tool", "args": {}}]}))
        assert out is None
    finally:
        adapt._registered_names = _ORIG_REG
    print("ok unregistered_tool_rejected")


def test_malformed_output_rejected():
    adapt._registered_names = lambda: {"app_open"}
    try:
        assert adapt.adapt(CACHED, "x", chat_fn=_chat_returning("not json{")) is None
        # valid JSON but wrong shape
        assert adapt.adapt(CACHED, "x",
                           chat_fn=_chat_returning({"nope": 1})) is None
    finally:
        adapt._registered_names = _ORIG_REG
    print("ok malformed_output_rejected")


def test_chat_error_is_none():
    def _boom(model, messages):
        raise RuntimeError("model down")
    assert adapt.adapt(CACHED, "x", chat_fn=_boom) is None
    print("ok chat_error_is_none")


def test_validate_direct():
    adapt._registered_names = lambda: {"app_open"}
    try:
        assert adapt.validate(CACHED, [{"name": "app_open", "args": {"name": "Y"}}])
        assert not adapt.validate(CACHED, [{"name": "other", "args": {}}])
        assert not adapt.validate(CACHED, None)
        assert not adapt.validate(CACHED, [])
    finally:
        adapt._registered_names = _ORIG_REG
    print("ok validate_direct")


_TESTS = [test_valid_adaptation_passes, test_tool_name_drift_rejected,
          test_call_count_drift_rejected, test_unregistered_tool_rejected,
          test_malformed_output_rejected, test_chat_error_is_none,
          test_validate_direct]


if __name__ == "__main__":
    fails = 0
    for t in _TESTS:
        try:
            t()
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"FAIL {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(_TESTS) - fails}/{len(_TESTS)} passed")
    sys.exit(1 if fails else 0)
