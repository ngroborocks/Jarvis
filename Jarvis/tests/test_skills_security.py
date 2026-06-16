"""
Security-privacy batch — defensive, info-only, domain-tightened Boundaries.
All 4 stay information-only (no offensive/write action). Run:
    python -m tests.test_skills_security
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from skills import registry as skill_registry


def test_security_boundaries_defensive_only():
    disc = skill_registry.discover()
    checks = {
        "password-hygiene": ("offensive", "rule #3"),
        "privacy-audit": ("offensive", "read-only"),
        "backup-verify": ("rule #8", "deferred"),
        "update-check": ("auto-install", "deferred"),
    }
    for name, tokens in checks.items():
        s = disc[name]
        body = s.load()
        assert "## Boundaries" in body, f"{name}: no Boundaries"
        assert "Defensive" in body, f"{name}: not marked defensive"
        for tok in tokens:
            assert tok in body, f"{name}: boundary missing {tok!r}"
        assert s.tools == (), f"{name}: should carry no action tool"
        # registry test accepts 'defensive' or 'not ' in the description.
        d = s.description.lower()
        assert "defensive" in d or "not " in d
        assert "Status:** stub" not in body, f"{name} still a stub"
    print("ok  security-privacy: 4 defensive info-only skills; writes deferred")


_TESTS = [test_security_boundaries_defensive_only]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} SECURITY-PRIVACY BATCH TESTS PASSED")
