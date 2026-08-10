"""
Vault — tier-three long-term memory (CLAUDE.md memory tiers; dispatch_vault_build.md).

The three memory tiers:
  1. Working memory  — live, in RAM (brain/llm.py `messages`). Wiped by FORGET-ALL.
  2. Journal         — append-only chronological log (journal.md). Survives FORGET-ALL.
  3. Long-term vault — THIS MODULE. Permanent, structured, linked knowledge.

The vault is an Obsidian-compatible tree of plain-markdown notes with optional
YAML frontmatter and `[[wikilink]]` syntax, so the Obsidian graph view and the
`linked()` traverser both work off the same files:

    vault/
      raw/        unprocessed captures — quick dumps, transcripts, scratch
      wiki/       processed, linked notes — the durable knowledge layer
      outputs/    finished deliverables written back by dispatched jobs

It is NOT a session log and is NOT reloaded into RAM — it is queried by
searching files and traversing links. Everything here is local file I/O: there
are **no embeddings, no vector store, and no network/API calls**, which is what
lets the local fast lane read it without escalating to the Claude API.

Modular by design (CLAUDE.md convention): the whole tier sits behind this one
swappable module. Point it at a different root with `JARVIS_VAULT_DIR` (used by
the tests) or `set_root()`.
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path

# --- root + subfolders -------------------------------------------------------
# Anchored to the project root (the folder holding memory/), so it doesn't move
# with the current working directory — mirrors state.py's _CODE_DIR reasoning.
# Overridable via env (tests point this at a temp dir) or set_root().
_DEFAULT_ROOT = Path(__file__).resolve().parent.parent / "vault"
VAULT_DIR: Path = Path(os.getenv("JARVIS_VAULT_DIR") or _DEFAULT_ROOT)

_SUBFOLDERS = ("raw", "wiki", "outputs")


def set_root(path: str | Path) -> None:
    """Repoint the vault at a different root (used by tests). Additive — no
    existing caller relies on this; production uses the default/env root."""
    global VAULT_DIR
    VAULT_DIR = Path(path)


def raw_dir() -> Path:
    return VAULT_DIR / "raw"


def wiki_dir() -> Path:
    return VAULT_DIR / "wiki"


def outputs_dir() -> Path:
    return VAULT_DIR / "outputs"


def _ensure_tree() -> None:
    for name in _SUBFOLDERS:
        (VAULT_DIR / name).mkdir(parents=True, exist_ok=True)


# --- small helpers -----------------------------------------------------------

_WIKILINK_RE = re.compile(r"\[\[([^\]]+)\]\]")


def _slug(title: str) -> str:
    """Filename-safe slug: lowercase, alnum + hyphens."""
    s = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")
    return s or "note"


def _unique_path(folder: Path, stem: str, ext: str = ".md") -> Path:
    """First free `<folder>/<stem>(.md|-2.md|-3.md...)`."""
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / f"{stem}{ext}"
    n = 2
    while candidate.exists():
        candidate = folder / f"{stem}-{n}{ext}"
        n += 1
    return candidate


def _frontmatter(title: str, tags: list[str] | None = None) -> str:
    lines = ["---", f"title: {title}",
             f"created: {datetime.now().isoformat(timespec='seconds')}"]
    if tags:
        lines.append(f"tags: [{', '.join(tags)}]")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def _parse_frontmatter(text: str) -> dict[str, str]:
    """Pull simple `key: value` pairs from a leading `--- ... ---` block.
    Deliberately tiny (no yaml dependency) — the vault only writes flat scalars."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    out: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            out[k.strip()] = v.strip()
    return out


def _links_block(links: list[str] | None) -> str:
    """Render a markdown section of `[[wikilinks]]` for the given note titles."""
    if not links:
        return ""
    bullets = "\n".join(f"- [[{link}]]" for link in links)
    return f"\n## Links\n{bullets}\n"


def _all_notes() -> list[Path]:
    if not VAULT_DIR.exists():
        return []
    return sorted(VAULT_DIR.rglob("*.md"))


def _resolve_note(note: str | Path) -> Path | None:
    """Resolve a note reference (Path, filename, slug, or title) to a real file."""
    p = Path(note)
    if p.is_file():
        return p
    target = _slug(p.stem if p.suffix else str(note))
    # 1) match by filename stem (slug)
    for cand in _all_notes():
        if _slug(cand.stem) == target:
            return cand
    # 2) match by frontmatter title
    raw_title = str(note).strip().lower()
    for cand in _all_notes():
        fm = _parse_frontmatter(_safe_read(cand))
        if fm.get("title", "").strip().lower() == raw_title:
            return cand
    return None


def _safe_read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


# --- public interface --------------------------------------------------------

def capture(text: str, title: str | None = None,
            tags: list[str] | None = None) -> Path:
    """Write an unprocessed note to `raw/`. Returns the file path.

    This is the quick-dump entry: transcripts, scratch, voice notes, and the
    working-memory summaries produced by the RAM budget (brain/memory_budget.py).
    `tags` defaults to ['raw']; callers (e.g. the notes skill) pass their own,
    such as ['note'], so they can find their captures later via frontmatter."""
    _ensure_tree()
    stem = _slug(title) if title else "capture-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    path = _unique_path(raw_dir(), stem)
    body = _frontmatter(title or stem, tags=tags if tags is not None else ["raw"]) + (text or "")
    path.write_text(body if body.endswith("\n") else body + "\n", encoding="utf-8")
    return path


def promote(raw_path: str | Path, links: list[str] | None = None) -> Path:
    """Move a raw capture into `wiki/` as a linked, durable note.

    Inserts `[[wikilinks]]` for any `links` so the graph connects, then removes
    the original raw file (a promotion, not a copy). Returns the wiki path."""
    _ensure_tree()
    src = Path(raw_path)
    if not src.is_file():
        resolved = _resolve_note(raw_path)
        if resolved is None:
            raise FileNotFoundError(f"no such raw note: {raw_path!r}")
        src = resolved
    content = _safe_read(src)
    fm = _parse_frontmatter(content)
    title = fm.get("title") or src.stem
    dest = _unique_path(wiki_dir(), _slug(title))
    promoted = content.rstrip("\n") + "\n" + _links_block(links)
    dest.write_text(promoted, encoding="utf-8")
    try:
        src.unlink()                      # promotion = move, not copy
    except OSError:
        pass
    return dest


def write_output(title: str, body: str, links: list[str] | None = None) -> Path:
    """Write a finished report into `outputs/` as a linked `.md`.

    This is what dispatched Claude jobs call on completion so every finished
    job leaves a linked note behind (see agents/dispatch.py)."""
    _ensure_tree()
    path = _unique_path(outputs_dir(), _slug(title))
    content = _frontmatter(title, tags=["output"]) + (body or "") + _links_block(links)
    path.write_text(content if content.endswith("\n") else content + "\n",
                    encoding="utf-8")
    return path


def read(note: str | Path) -> str:
    """Read a single note's full contents (frontmatter included)."""
    resolved = _resolve_note(note)
    if resolved is None:
        raise FileNotFoundError(f"note not found in vault: {note!r}")
    return _safe_read(resolved)


def search(query: str) -> list[Path]:
    """Keyword/filename match across the whole vault. Plain text only —
    no embeddings, no vector store, NO network/API calls. Returns matching
    paths (filename hits first, then body hits), de-duplicated."""
    q = (query or "").strip().lower()
    if not q:
        return []
    name_hits: list[Path] = []
    body_hits: list[Path] = []
    for path in _all_notes():
        if q in path.stem.lower():
            name_hits.append(path)
        elif q in _safe_read(path).lower():
            body_hits.append(path)
    return name_hits + body_hits


def linked(note: str | Path) -> list[Path]:
    """Resolve the `[[wikilinks]]` inside a note to real paths, so the graph
    can be traversed programmatically. Unresolvable links are skipped."""
    resolved = _resolve_note(note)
    if resolved is None:
        raise FileNotFoundError(f"note not found in vault: {note!r}")
    out: list[Path] = []
    seen: set[Path] = set()
    for name in _WIKILINK_RE.findall(_safe_read(resolved)):
        target = _resolve_note(name.strip())
        if target is not None and target not in seen:
            seen.add(target)
            out.append(target)
    return out


def recall(query: str, *, top: int = 3) -> str:
    """Fast-lane retrieval: search the vault, read the top matches, and pull in
    their linked notes — using nothing but file I/O so the local lane can answer
    WITHOUT escalating to the Claude API (dispatch_vault_build.md §4). Returns
    the concatenated note text, or '' when nothing matches."""
    hits = search(query)
    if not hits:
        return ""
    chunks: list[str] = []
    seen: set[Path] = set()
    for path in hits[:top]:
        if path in seen:
            continue
        seen.add(path)
        chunks.append(_safe_read(path))
        for lp in linked(path):
            if lp not in seen:
                seen.add(lp)
                chunks.append(_safe_read(lp))
    return "\n\n---\n\n".join(c for c in chunks if c.strip())


def purge(*, confirm: bool = False) -> bool:
    """Guarded teardown of the ENTIRE vault. This is the ONLY path allowed to
    delete the vault (dispatch_vault_build.md §7): FORGET-ALL must never reach
    it. The `confirm=True` guard mirrors the Supervisor's guarded PURGE switch —
    a caller cannot wipe the long-term store by accident.

    Returns True if the vault was removed, False if the guard was not satisfied."""
    if not confirm:
        return False
    if VAULT_DIR.exists():
        shutil.rmtree(VAULT_DIR)
    return True
