r"""
Rule #8 enforcement — the Jarvis project folder is off-limits to Jarvis itself.

This is the *software* half of the three-layer protection described in CLAUDE.md
(the OS-ACL half is the manual lock/unlock scripts in tools\). Everything that is
about to run a shell command, choose a working directory, or touch a file path on
Neil's behalf must route through these helpers first. They are deliberately
dependency-free and LLM-free so they can't be talked out of refusing.

Single source of truth: supervisor.py and agents/dispatch.py both import from here
so there is exactly one definition of "protected".
"""

import os

# The protected root. Anything inside this tree (the Jarvis repo) is off-limits.
# realpath (not abspath) so a symlink/Windows junction can't disguise the target.
PROTECTED_ROOT = os.path.realpath(r"C:\Users\NEILG\Desktop\Jarvis")


def is_protected_path(path: str) -> bool:
    """
    Return True if `path` is the protected root or anything inside it.

    Uses os.path.commonpath rather than a string startswith so a sibling folder
    like `...\\Jarvis_backup` is NOT falsely flagged (startswith would match it).
    """
    if not path:
        return False
    try:
        target = os.path.realpath(path)   # resolves symlinks/junctions, not just ..
    except (OSError, ValueError):
        return False
    try:
        return os.path.commonpath([target, PROTECTED_ROOT]) == PROTECTED_ROOT
    except ValueError:
        # Different drives (e.g. D:\ vs C:\) → can't be inside the protected root.
        return False


def assert_safe_workdir(path: str) -> None:
    """Raise PermissionError if `path` is inside the protected project folder."""
    if is_protected_path(path):
        raise PermissionError(
            f"Refused: working directory {path!r} is inside the protected Jarvis "
            f"project folder ({PROTECTED_ROOT}). Rule #8 — Jarvis may never touch "
            f"its own files."
        )


def assert_safe_file_op(path: str, op: str = "access") -> None:
    """Raise PermissionError if `path` is inside the protected project folder."""
    if is_protected_path(path):
        raise PermissionError(
            f"Refused: {op} on {path!r} — inside the protected Jarvis project "
            f"folder ({PROTECTED_ROOT}). Rule #8."
        )


def check_command_safety(cmd) -> None:
    """
    Scan a shell command for references to the protected path; raise PermissionError
    if any token resolves inside it.

    Call this BEFORE any subprocess.run() / os.system() / shell tool execution.
    Accepts either a string command or an argv list. We flag any token that is an
    ABSOLUTE path inside the protected tree, or that contains the protected root
    as a substring (catches an embedded `...\\Desktop\\Jarvis\\...` reference).

    We deliberately do NOT resolve relative tokens against the current working
    directory: the Supervisor's own CWD is the protected folder, so every relative
    filename (including ordinary words in a dispatch prompt) would falsely match.
    A job's actual working directory is validated separately by assert_safe_workdir.
    """
    root_lower = PROTECTED_ROOT.lower()
    # Scan the WHOLE command string first: splitting on whitespace can break a
    # path that contains spaces across two tokens, hiding the protected root.
    raw_joined = (" ".join(str(t) for t in cmd)
                  if isinstance(cmd, (list, tuple)) else str(cmd))
    if root_lower in raw_joined.lower():
        raise PermissionError(
            f"Refused: command references the protected Jarvis folder. Rule #8.")
    tokens = cmd if isinstance(cmd, (list, tuple)) else str(cmd).split()
    for raw in tokens:
        tok = str(raw).strip().strip('"').strip("'")
        if not tok:
            continue
        if root_lower in tok.lower() or (os.path.isabs(tok) and is_protected_path(tok)):
            raise PermissionError(
                f"Refused: command references the protected Jarvis folder "
                f"({tok!r}). Rule #8."
            )
