"""
Travel-local batch — reuse-only wiring + gating + deferred booking. Run:
    python -m tests.test_skills_travel
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry, bootstrap  # noqa: F401
from skills import registry as skill_registry


def test_travel_wiring_and_gating():
    bootstrap.register_all()
    disc = skill_registry.discover()
    expect = {
        "maps-local": ("browser_tab", "web_search"),
        "booking-research": ("web_search", "summarize_url"),
        "trip-planning": ("web_search", "task_add"),
    }
    for name, tools in expect.items():
        assert disc[name].tools == tools, f"{name}: {disc[name].tools}"
        for t in tools:
            assert registry.get(t) is not None, f"{name}: {t} missing"
    # Network tools stay gated; booking is research-only (no booking tool).
    assert registry.get("web_search").gated and registry.get("summarize_url").gated
    assert "RESEARCH ONLY" in disc["booking-research"].load()
    assert registry.get("flight_book") is None
    print("ok  travel skills reuse gated search; booking deferred")


_TESTS = [test_travel_wiring_and_gating]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} TRAVEL-LOCAL BATCH TESTS PASSED")
