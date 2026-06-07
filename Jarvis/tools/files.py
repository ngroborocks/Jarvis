"""
File system access (Phase 4A).

Jarvis can search, read, summarize, and open files on Neil's machine when asked.
Rule #8 is enforced on every operation: the Jarvis project folder is read-only for
Jarvis itself, so any path inside it is refused.

Safety contract (from CLAUDE.md):
  - Read and search are always safe.
  - Open launches the file in its default app — no modification.
  - Write / delete / move ALWAYS require an explicit confirm step (not in 4A —
    those come in a later pass when the confirm flow is built).

Registered tools (all SAFE — not gated):
  file_search(query)       search by name / extension / keywords
  file_read(path)          return up to ~4000 chars of a text file
  file_open(path)          open in appropriate app via os.startfile
  file_summarize(path)     read + ask the LLM to summarize (LLM call)
"""

import os
import shutil
import subprocess
from pathlib import Path

from security.paths import assert_safe_file_op
from tools import registry

# Common locations to search. Expand as Neil's layout becomes clearer.
_SEARCH_ROOTS = [
    Path.home() / "Desktop",
    Path.home() / "Documents",
    Path.home() / "Downloads",
    Path.home() / "source",          # common VS Code projects location
    Path.home() / "projects",
    Path("C:/Users/NEILG/source"),   # explicit fallback
]
_SEARCH_ROOTS = [p for p in _SEARCH_ROOTS if p.exists()]

# Extensions treated as plain text (safe to read and content-search).
_TEXT_EXTS = {
    ".txt", ".md", ".py", ".js", ".ts", ".json", ".yaml", ".yml",
    ".toml", ".ini", ".cfg", ".csv", ".html", ".css", ".sh", ".ps1",
    ".bat", ".c", ".cpp", ".h", ".java", ".go", ".rs", ".rb",
}

_READ_LIMIT = 4000          # chars returned by file_read / file_summarize


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #

def _rg_available() -> bool:
    return shutil.which("rg") is not None


def _search_by_name(query: str, roots: list[Path],
                    max_results: int = 10) -> list[Path]:
    """Find files whose names contain `query` (case-insensitive)."""
    q = query.lower()
    found: list[Path] = []
    for root in roots:
        for p in root.rglob("*"):
            if p.is_file() and q in p.name.lower():
                found.append(p)
                if len(found) >= max_results:
                    return found
    return found


def _search_by_content_rg(query: str, roots: list[Path],
                           max_results: int = 5) -> list[Path]:
    """Full-text search using ripgrep (fast path)."""
    args = ["rg", "--files-with-matches", "--ignore-case",
            "--max-count", "1", "--", query]
    for root in roots:
        args.append(str(root))
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=15)
        lines = [l.strip() for l in proc.stdout.splitlines() if l.strip()]
        return [Path(l) for l in lines[:max_results]]
    except Exception:
        return []


def _search_by_content_py(query: str, roots: list[Path],
                           max_results: int = 5) -> list[Path]:
    """Fallback content search: scan text files for query substring."""
    q = query.lower()
    found: list[Path] = []
    for root in roots:
        for p in root.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in _TEXT_EXTS:
                continue
            try:
                if q in p.read_text(encoding="utf-8", errors="ignore").lower():
                    found.append(p)
                    if len(found) >= max_results:
                        return found
            except OSError:
                continue
    return found


# --------------------------------------------------------------------------- #
# Registered tools                                                              #
# --------------------------------------------------------------------------- #

def _file_search(query: str) -> str:
    """
    Search for files matching `query` by name first, then by content.
    Returns a spoken list of up to 5 matches.
    """
    if not query or not query.strip():
        raise registry.ToolError("file_search: empty query")

    hits: list[Path] = []

    # 1. Name match (fast, always runs).
    hits = _search_by_name(query, _SEARCH_ROOTS, max_results=5)

    # 2. Content match (if name search came up short).
    if len(hits) < 3:
        if _rg_available():
            extra = _search_by_content_rg(query, _SEARCH_ROOTS)
        else:
            extra = _search_by_content_py(query, _SEARCH_ROOTS)
        for p in extra:
            if p not in hits:
                hits.append(p)
                if len(hits) >= 5:
                    break

    if not hits:
        return f"I couldn't find any files matching {query!r}, sir."

    names = [p.name for p in hits[:5]]
    loc = str(hits[0].parent) if hits else ""
    reply = f"I found {len(hits)} file{'s' if len(hits) != 1 else ''}, sir: "
    reply += ", ".join(names)
    if loc:
        reply += f". The first is in {loc}."
    return reply


def _file_read(path: str) -> str:
    """Read and return up to _READ_LIMIT chars of a text file."""
    p = Path(path).expanduser().resolve()
    assert_safe_file_op(str(p), "read")
    if not p.exists():
        raise registry.ToolError(f"file not found: {p}")
    if not p.is_file():
        raise registry.ToolError(f"not a file: {p}")
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
    except OSError as e:
        raise registry.ToolError(f"couldn't read {p.name}: {e}") from e
    if len(text) > _READ_LIMIT:
        text = text[:_READ_LIMIT] + f"\n[…truncated at {_READ_LIMIT} chars]"
    return text


def _file_open(path: str) -> str:
    """Open a file in its associated application (read-only intent; no modification)."""
    p = Path(path).expanduser().resolve()
    assert_safe_file_op(str(p), "open")
    if not p.exists():
        raise registry.ToolError(f"file not found: {p}")
    try:
        os.startfile(str(p))        # Windows: opens in default app
    except Exception as e:
        raise registry.ToolError(f"couldn't open {p.name}: {e}") from e
    return f"Opened {p.name}, sir."


def _file_summarize(path: str) -> str:
    """Read a text file and ask the local LLM for a spoken summary."""
    content = _file_read(path)      # raises ToolError on any file problem
    p = Path(path).name
    try:
        from brain import llm
        summary = llm.think(
            f"Summarize the following file ({p!r}) in two or three spoken sentences, "
            f"no markdown:\n\n{content}"
        )
        return summary
    except Exception as e:
        raise registry.ToolError(f"summarize failed: {e}") from e


registry.register("file_search", _file_search,
                  description="Search for files by name or content.")
registry.register("file_read", _file_read,
                  description="Read a text file and return its contents.")
registry.register("file_open", _file_open,
                  description="Open a file in its default application.")
registry.register("file_summarize", _file_summarize,
                  description="Read a file and return a spoken summary.")
