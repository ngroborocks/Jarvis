"""
Home-IoT batch — network_info (local, read-only) + deferred smart-home. Run:
    python -m tests.test_skills_home
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry, bootstrap, netinfo  # noqa: F401
from skills import registry as skill_registry


def test_network_info_runs_and_safe():
    out = netinfo.network_info()
    assert isinstance(out, str) and "machine" in out and "sir" in out
    t = registry.get("network_info")
    assert t is not None and not t.gated
    from brain import agent
    assert "network_info" in agent._SAFE_TOOLS
    print("ok  network_info: returns hostname/IP line; local + safe")


def test_network_info_no_ip_path():
    # Force the no-IP branch -> explicit spoken line, never a crash.
    orig = netinfo.socket.gethostbyname_ex
    try:
        netinfo.socket.gethostbyname_ex = lambda h: (h, [], ["127.0.0.1"])
        out = netinfo.network_info()
        assert "couldn't resolve a local IP" in out
    finally:
        netinfo.socket.gethostbyname_ex = orig
    print("ok  network_info: no-IP -> explicit line (never silent)")


def test_home_wiring_and_deferred_smarthome():
    bootstrap.register_all()
    disc = skill_registry.discover()
    assert disc["network"].tools == ("network_info",)
    # smart-home control is deferred (external write, no integration).
    assert disc["smart-home"].tools == ()
    body = disc["smart-home"].load()
    assert "DEFERRED" in body and "confirm gate" in body
    assert registry.get("light_on") is None
    print("ok  home-iot: network wired; smart-home control deferred")


_TESTS = [
    test_network_info_runs_and_safe,
    test_network_info_no_ip_path,
    test_home_wiring_and_deferred_smarthome,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} HOME-IOT BATCH TESTS PASSED")
