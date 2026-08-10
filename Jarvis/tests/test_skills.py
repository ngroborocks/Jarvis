"""
Skill registry tests (skills/registry.py).

Verifies the registry discovers every scaffolded skill, that each SKILL.md has
valid frontmatter with a non-empty description, that bodies lazy-load, and that
the info-only branches carry a ## Boundaries section. Run from the code dir:
    python -m tests.test_skills
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from skills import registry

EXPECTED_BRANCHES = {
    "expert-knowledge": 9, "development": 11, "system-control": 8,
    "communication": 5, "information": 6, "content-creative": 8,
    "productivity": 7, "home-iot": 2, "entertainment": 4,
    "health-wellness": 5, "learning": 5, "travel-local": 3,
    "security-privacy": 4, "money-ops": 3, "meta": 6,
}
EXPECTED_TOTAL = sum(EXPECTED_BRANCHES.values())          # 86

# Info-only skills that must carry the ## Boundaries guardrail.
BOUNDARY = {
    "medical-reference", "legal-reference", "finance-markets", "stocks-watch",
    "symptom-log", "medication-tracker", "fitness", "nutrition", "sleep",
    "password-hygiene", "privacy-audit", "backup-verify", "update-check",
    "invoicing", "expense-report", "subscription-audit",
}


def test_discovers_all_skills():
    found = registry.discover()
    assert len(found) == EXPECTED_TOTAL, \
        f"expected {EXPECTED_TOTAL} skills, found {len(found)}"
    print(f"ok  registry discovers all {EXPECTED_TOTAL} skills")


def test_per_branch_counts():
    got = {b: len(v) for b, v in registry.branches().items()}
    assert got == EXPECTED_BRANCHES, f"branch counts differ: {got}"
    print(f"ok  per-branch counts match ({len(EXPECTED_BRANCHES)} branches)")


def test_valid_frontmatter():
    for name, skill in registry.discover().items():
        assert skill.name == name
        assert skill.path.parent.name == name, \
            f"{name}: folder/name mismatch ({skill.path.parent.name})"
        assert skill.description.strip(), f"{name}: empty description"
        fm = registry.parse_frontmatter(skill.path.read_text(encoding="utf-8"))
        assert fm.get("name") == name, f"{name}: frontmatter name mismatch"
        assert fm.get("description", "").strip(), f"{name}: no frontmatter description"
    print("ok  every SKILL.md has valid frontmatter + non-empty description")


def test_lazy_load_body():
    skill = registry.get("regex")
    assert skill is not None, "registry.get('regex') returned None"
    body = skill.load()
    assert "## TODO" in body, "lazy-loaded body missing ## TODO"
    print("ok  lazy-load returns the SKILL.md body")


def test_boundary_skills_guardrailed():
    found = registry.discover()
    for name in BOUNDARY:
        assert name in found, f"boundary skill not discovered: {name}"
        body = found[name].load()
        assert "## Boundaries" in body, f"{name}: missing ## Boundaries section"
        d = found[name].description.lower()
        assert ("not " in d or "defensive" in d), \
            f"{name}: info-only limit not baked into description"
    print(f"ok  all {len(BOUNDARY)} info-only skills carry ## Boundaries + limit")


_TESTS = [test_discovers_all_skills, test_per_branch_counts,
          test_valid_frontmatter, test_lazy_load_body,
          test_boundary_skills_guardrailed]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} SKILL REGISTRY TESTS PASSED")
