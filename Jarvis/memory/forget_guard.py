"""
FORGET-ALL guard — additive, declarative protected-paths registry.

CLAUDE.md hard rule #1 + the vault spec (dispatch_vault_build.md §5) require that
FORGET-ALL never touches the long-term vault, the journal, or the skill tree —
only the guarded PURGE may delete the vault.

IMPORTANT (additive-only): the existing FORGET-ALL path is
  killswitch.do_forget()  ->  brain.llm.forget()  ->  `del messages[1:]`
i.e. it is a pure in-RAM wipe of the working-memory list. It does **no filesystem
I/O at all**, so the vault and journal are already safe by construction — nothing
in the Supervisor, killswitch, or llm needed to change.

This module exists to make that guarantee EXPLICIT and TESTABLE rather than
accidental. It declares which on-disk paths must survive a FORGET-ALL and offers
helpers that any *future* path-based wipe must consult. It is never imported by
the current kill-switch logic, so adding it changes no existing behavior.
"""

from __future__ import annotations

import os
from pathlib import Path

from memory import vault

# Anchor: the project root (folder holding memory/), matching state.JOURNAL.
_CODE_DIR = Path(__file__).resolve().parent.parent
_JOURNAL = _CODE_DIR / "journal.md"
_SKILLS = _CODE_DIR / "skills"


def protected_paths() -> list[Path]:
    """The on-disk paths a FORGET-ALL must leave completely untouched:
    the long-term vault, the recovery journal, and the persistent skill tree."""
    return [vault.VAULT_DIR, _JOURNAL, _SKILLS]


def is_forget_protected(path: str | Path) -> bool:
    """True if `path` is, or lives inside, anything a FORGET-ALL must not wipe."""
    try:
        target = Path(path).resolve()
    except OSError:
        target = Path(path)
    for prot in protected_paths():
        try:
            prot_r = prot.resolve()
        except OSError:
            prot_r = prot
        if target == prot_r:
            return True
        if prot_r in target.parents:
            return True
    return False


def assert_forget_safe(path: str | Path) -> None:
    """Raise if a wipe is about to touch a FORGET-protected path. A future
    path-based FORGET implementation should call this before deleting anything;
    the current in-RAM FORGET has nothing to guard."""
    if is_forget_protected(path):
        raise PermissionError(
            f"FORGET-ALL must not touch protected path: {os.fspath(path)} "
            f"(vault/journal/skills survive FORGET; only guarded PURGE may delete the vault)")
