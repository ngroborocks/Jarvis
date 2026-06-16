"""
Money-ops batch — info/organization only, money-tightened Boundaries.
All 3 stay information-only; sending/charging/cancelling are deferred. Run:
    python -m tests.test_skills_money
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from skills import registry as skill_registry


def test_money_boundaries_no_money_movement():
    disc = skill_registry.discover()
    checks = {
        "expense-report": ("accountant", "tax"),
        "invoicing": ("deferred", "charge"),
        "subscription-audit": ("cancel", "billing"),
    }
    for name, tokens in checks.items():
        s = disc[name]
        body = s.load()
        assert "## Boundaries" in body, f"{name}: no Boundaries"
        for tok in tokens:
            assert tok in body, f"{name}: boundary missing {tok!r}"
        assert s.tools == (), f"{name}: should carry no action tool"
        assert "not " in s.description.lower()
        assert "Status:** stub" not in body, f"{name} still a stub"
    # No money-moving tool was registered for these.
    from tools import registry, bootstrap
    bootstrap.register_all()
    for t in ("invoice_send", "subscription_cancel", "expense_pay"):
        assert registry.get(t) is None, f"{t} should not exist"
    print("ok  money-ops: 3 info-only skills; no money-movement tools exist")


_TESTS = [test_money_boundaries_no_money_movement]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} MONEY-OPS BATCH TESTS PASSED")
