"""
Expert-knowledge batch tests — safe calculator + tightened boundaries + wiring.

Offline. The calculator's failure paths (empty, bad syntax, unsupported, div0,
no-eval safety) are tested explicitly. Run:
    python -m tests.test_skills_expert
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry, bootstrap, calculate  # noqa: F401
from skills import registry as skill_registry


# --- calculator --------------------------------------------------------------
def test_calculate_arithmetic():
    assert "is 7," in calculate.calculate("3 + 4")
    assert "is 8," in calculate.calculate("2 ** 3")
    assert "is 5," in calculate.calculate("sqrt(25)")
    print("ok  calculate: arithmetic, power, sqrt")


def test_calculate_failure_paths():
    assert "What should I calculate" in calculate.calculate("")
    assert "couldn't parse" in calculate.calculate("3 +")
    assert "division by zero" in calculate.calculate("1/0")
    # No eval surface: names/attributes/imports are rejected, not executed.
    assert "safe arithmetic" in calculate.calculate("__import__('os')") \
        or "couldn't parse" in calculate.calculate("__import__('os')")
    assert "safe arithmetic" in calculate.calculate("os.system")
    print("ok  calculate: empty/bad-syntax/div0/no-eval -> spoken, never executes")


def test_calculate_safe_and_registered():
    t = registry.get("calculate")
    assert t is not None and not t.gated
    from brain import agent
    assert "calculate" in agent._SAFE_TOOLS
    print("ok  calculate registered local + in _SAFE_TOOLS")


# --- boundaries + wiring -----------------------------------------------------
def test_domain_boundaries_tightened():
    disc = skill_registry.discover()
    fin = disc["finance-markets"].load()
    assert "NOT financial advice" in fin and "buying/selling/" in fin
    leg = disc["legal-reference"].load()
    assert "NOT legal advice" in leg and "solicitor-client" in leg
    med = disc["medical-reference"].load()
    assert "NOT medical advice" in med and "diagnose" in med
    # Each still carries the ## Boundaries header the registry test checks.
    for n in ("finance-markets", "legal-reference", "medical-reference"):
        assert "## Boundaries" in disc[n].load()
    print("ok  finance/legal/medical boundaries tightened to their domains")


def test_expert_wiring():
    bootstrap.register_all()
    disc = skill_registry.discover()
    assert disc["math"].tools == ("calculate",)
    assert disc["science-research"].tools == ("summarize_url", "web_search")
    for t in ("calculate", "summarize_url", "web_search"):
        assert registry.get(t) is not None
    # Open knowledge skills carry no action tool (smart lane), not stubs.
    for n in ("economics", "geopolitics", "history", "philosophy"):
        assert disc[n].tools == ()
        assert "Status:** stub" not in disc[n].load(), f"{n} still a stub"
    print("ok  expert wiring; math->calculate; science->gated search")


_TESTS = [
    test_calculate_arithmetic,
    test_calculate_failure_paths,
    test_calculate_safe_and_registered,
    test_domain_boundaries_tightened,
    test_expert_wiring,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} EXPERT-KNOWLEDGE BATCH TESTS PASSED")
