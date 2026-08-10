"""
Entertainment batch tests — reuse-only wiring + gating + deferred add-ons.

No new tools; this asserts each skill's reused tools resolve, gating holds, and
the gated/optional add-ons are documented as deferred. Run:
    python -m tests.test_skills_entertainment
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry, bootstrap  # noqa: F401
from skills import registry as skill_registry


def test_entertainment_wiring():
    bootstrap.register_all()
    disc = skill_registry.discover()
    expect = {
        "streaming-control": ("obs_start_stream", "obs_stop_stream", "obs_scene"),
        "gaming": ("app_open",),
        "music": ("app_open",),
        "recommendations": ("web_search",),
    }
    for name, tools in expect.items():
        assert disc[name].tools == tools, f"{name}: {disc[name].tools}"
        for t in tools:
            assert registry.get(t) is not None, f"{name}: tool {t} missing"
    print("ok  entertainment skills reuse existing tools (all resolve)")


def test_gating_and_safety():
    from brain import agent
    # web_search stays gated + out of _SAFE_TOOLS.
    assert registry.get("web_search").gated
    assert "web_search" not in agent._SAFE_TOOLS
    # streaming-control documents rule #2 (no input into Valorant).
    assert "Vanguard" in skill_registry.get("streaming-control").load()
    print("ok  recommendations search gated; streaming honours rule #2")


def test_optional_addons_deferred():
    disc = skill_registry.discover()
    assert "STEAM_API_KEY" in disc["gaming"].load()       # gated TODO
    assert "SPOTIFY_CLIENT_ID" in disc["music"].load()    # gated TODO
    # Neither Steam nor Spotify is wired as a tool yet.
    assert registry.get("steam_library") is None
    assert registry.get("spotify_play") is None
    print("ok  Steam/Spotify add-ons documented as gated TODOs, not built")


_TESTS = [
    test_entertainment_wiring,
    test_gating_and_safety,
    test_optional_addons_deferred,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} ENTERTAINMENT-BATCH TESTS PASSED")
