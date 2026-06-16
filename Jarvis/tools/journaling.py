"""
Journaling (Productivity batch).

A dated personal journal kept in the vault as a single Markdown note,
`vault/journal-entries.md` (REUSES `memory/vault.VAULT_DIR`, the same root the
`tasks` and `notes` skills use). Append-only and read — never deletes — so it is
safe in `_SAFE_TOOLS`.

Distinct from:
- `journal.md` (repo root) — the verbatim conversation log for memory reload.
- `memory/thoughts/` — one structured line per turn (telemetry).
This is Neil's own reflective journal, on purpose, in the FORGET-protected vault
(survives FORGET-ALL; only a guarded PURGE could remove it).

Every failure (I/O error, empty entry, nothing yet) returns an explicit spoken
line — never a silent empty, never an uncaught traceback.
"""

from datetime import datetime

from memory import vault
from tools import registry


def _file():
    return vault.VAULT_DIR / "journal-entries.md"


def journal_add(text: str) -> str:
    """Append a dated entry to the journal."""
    text = (text or "").strip()
    if not text:
        return "What would you like me to put in your journal, sir?"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        vault.VAULT_DIR.mkdir(parents=True, exist_ok=True)
        with _file().open("a", encoding="utf-8") as f:
            f.write(f"- [{stamp}] {text}\n")
    except OSError as e:
        raise registry.ToolError(
            f"I couldn't write to your journal, sir: {e}") from e
    return "Added to your journal, sir."


def journal_read(_: str | None = None) -> str:
    """Read back the most recent journal entries."""
    path = _file()
    if not path.exists():
        return "Your journal is empty, sir — nothing written yet."
    try:
        lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
                 if ln.strip().startswith("- ")]
    except OSError as e:
        raise registry.ToolError(
            f"I couldn't read your journal, sir: {e}") from e
    if not lines:
        return "Your journal is empty, sir — nothing written yet."
    recent = lines[-5:]
    body = "; ".join(ln[2:] for ln in recent)
    return f"Your last {len(recent)} journal entries, sir: {body}"


registry.register("journal_add", journal_add,
                  description="Append a dated entry to Neil's vault journal.")
registry.register("journal_read", journal_read,
                  description="Read back the most recent vault journal entries.")
