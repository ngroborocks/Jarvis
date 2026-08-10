"""
Skill registry — discovers and lazy-loads the skill tree.

Each skill is a folder with a `SKILL.md` that carries YAML frontmatter
(`name`, `description`). The `description` is the catalog one-liner the router
matches against to decide which skill the moment needs — so discovery reads only
the cheap frontmatter, and the full SKILL.md body is loaded on demand via
`Skill.load()` (lazy-load, per jarvis_skill_catalog.md).

Layout:
    skills/<branch>/<skill-name>/SKILL.md

This is intentionally minimal (no external skill loader existed): it walks the
tree and parses frontmatter with a tiny dependency-free reader, matching the
vault's frontmatter convention.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SKILLS_DIR: Path = Path(os.getenv("JARVIS_SKILLS_DIR") or Path(__file__).resolve().parent)


@dataclass
class Skill:
    name: str
    description: str
    branch: str
    path: Path
    tools: tuple[str, ...] = ()      # registry tools backing a fleshed-out skill

    def load(self) -> str:
        """Read the full SKILL.md body on demand (lazy-load)."""
        return self.path.read_text(encoding="utf-8")


def parse_frontmatter(text: str) -> dict[str, str]:
    """Pull flat `key: value` pairs from a leading `--- ... ---` block.
    Tiny on purpose (no yaml dependency); strips surrounding quotes on values."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    out: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def discover() -> dict[str, Skill]:
    """Walk skills/<branch>/<skill>/SKILL.md and return {name: Skill}."""
    out: dict[str, Skill] = {}
    for skill_md in sorted(SKILLS_DIR.glob("*/*/SKILL.md")):
        fm = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
        name = fm.get("name") or skill_md.parent.name
        tools = tuple(t.strip() for t in fm.get("tools", "").split(",") if t.strip())
        out[name] = Skill(
            name=name,
            description=fm.get("description", ""),
            branch=skill_md.parent.parent.name,
            path=skill_md,
            tools=tools,
        )
    return out


def names() -> list[str]:
    return sorted(discover())


def branches() -> dict[str, list[str]]:
    """{branch: [skill names]} — useful for catalogs and the usage report."""
    out: dict[str, list[str]] = {}
    for skill in discover().values():
        out.setdefault(skill.branch, []).append(skill.name)
    return {b: sorted(v) for b, v in out.items()}


def get(name: str) -> Skill | None:
    return discover().get(name)


if __name__ == "__main__":
    found = discover()
    by_branch = branches()
    print(f"{len(found)} skills across {len(by_branch)} branches:")
    for branch in sorted(by_branch):
        print(f"  {branch}: {len(by_branch[branch])}")
