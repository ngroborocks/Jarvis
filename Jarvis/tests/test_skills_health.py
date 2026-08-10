"""
Health-wellness batch — info-only, domain-tightened Boundaries (offline).
All 5 stay information-only (no action tool). Run:
    python -m tests.test_skills_health
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from skills import registry as skill_registry


def test_health_boundaries_and_info_only():
    disc = skill_registry.discover()
    checks = {
        "fitness": ("personal-training", "injuries"),
        "nutrition": ("dietitian", "calorie"),
        "sleep": ("sleep-medicine", "insomnia"),
        "symptom-log": ("diagnosis", "emergency"),
        "medication-tracker": ("prescribing", "pharmacist"),
    }
    for name, tokens in checks.items():
        s = disc[name]
        body = s.load()
        assert "## Boundaries" in body, f"{name}: no Boundaries"
        for tok in tokens:
            assert tok in body, f"{name}: boundary missing {tok!r}"
        # Information-only: no action/backing tool.
        assert s.tools == (), f"{name}: should carry no action tool"
        # The info-only limit is still in the description (registry test relies on it).
        assert "not " in s.description.lower()
        assert "Status:** stub" not in body, f"{name} still a stub"
    print("ok  health-wellness: 5 info-only skills, domain boundaries tightened")


_TESTS = [test_health_boundaries_and_info_only]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} HEALTH-WELLNESS BATCH TESTS PASSED")
