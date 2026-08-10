"""
App-resolution tests (Task 2). Offline: a SYNTHETIC index (no machine scan) drives
the fuzzy matcher; the bridge's special-case routing is checked with stubs.
Confirms: known installed apps resolve (incl. "Riot Client"/"Riot Games
Launcher"); unknown names fail honestly (no match); "Valorant" routes to
launch_valorant, not generic app_open. Run:  python -m tests.test_appindex
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap, appindex
from tools import desktop as desk
from dispatch import bridge

_FAKE_INDEX = {
    "riot client": r"C:\Riot Games\Riot Client\RiotClientServices.exe",
    "obs studio": r"C:\Program Files\obs-studio\bin\64bit\obs64.exe",
    "spotify": r"C:\Users\x\AppData\Roaming\Spotify\Spotify.exe",
    "discord": r"C:\Users\x\AppData\Local\Discord\app\Discord.exe",
}


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_appidx_")))


def test_known_apps_resolve_fuzzily():
    riot = _FAKE_INDEX["riot client"]
    for name in ("riot", "Riot Client", "riot games launcher", "RIOT"):
        hit = appindex.resolve(name, index=_FAKE_INDEX)
        assert hit and hit[0] == riot, f"{name!r} should resolve to Riot Client"
    assert appindex.resolve("obs", index=_FAKE_INDEX)[0] == _FAKE_INDEX["obs studio"]
    assert appindex.resolve("spotify", index=_FAKE_INDEX)[0] == _FAKE_INDEX["spotify"]
    print("ok  known apps resolve fuzzily (Riot / Riot Client / Riot Games Launcher)")


def test_unknown_names_fail_honestly():
    for name in ("frobnicator", "qwerty zxcv", "the meaning of life"):
        assert appindex.resolve(name, index=_FAKE_INDEX) is None, name
    print("ok  unknown names -> no match (caller fails honestly)")


def test_scoring_is_confidence_gated():
    # A single weak overlap must not cross the confidence bar.
    assert appindex._score("riot", "riot client") >= 0.7
    assert appindex._score("notepad", "obs studio") < 0.7
    print("ok  fuzzy score gates on confidence (no weak false matches)")


def test_resolve_app_consults_index():
    # _resolve_app falls through to the index when _APPS / App Paths miss.
    desk_index = {"riot client": __file__}            # a path that exists
    orig = appindex.build_index
    try:
        appindex.build_index = lambda refresh=False: desk_index
        got = desk._resolve_app("riot games launcher")
        assert got == __file__, "resolve_app should use the installed-apps index"
    finally:
        appindex.build_index = orig
    print("ok  desktop._resolve_app uses the installed-apps index")


def test_valorant_routes_to_launch_valorant():
    _temp_vault()
    bootstrap.register_all()
    hits = {"valorant": 0, "app_open": 0}
    registry.register("launch_valorant",
                      lambda: hits.__setitem__("valorant", hits["valorant"] + 1) or "Launching Valorant, sir.")
    registry.register("app_open",
                      lambda name: hits.__setitem__("app_open", hits["app_open"] + 1) or f"Opening {name}, sir.")
    out = bridge.handle("launch Valorant", lambda t: "FALLBACK")
    assert "Valorant" in out and hits["valorant"] == 1 and hits["app_open"] == 0, \
        "Valorant must route to launch_valorant, not generic app_open"
    # A normal app still uses app_open.
    bridge.handle("open OBS", lambda t: "FALLBACK")
    assert hits["app_open"] == 1
    print("ok  'launch Valorant' -> launch_valorant; 'open OBS' -> app_open")


_TESTS = [
    test_known_apps_resolve_fuzzily,
    test_unknown_names_fail_honestly,
    test_scoring_is_confidence_gated,
    test_resolve_app_consults_index,
    test_valorant_routes_to_launch_valorant,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} APP-INDEX TESTS PASSED")
