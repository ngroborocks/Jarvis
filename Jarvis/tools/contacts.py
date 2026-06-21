"""
Contacts (Communication batch).

A simple personal address book kept in the vault as a single Markdown note,
`vault/contacts.md` (REUSES `memory/vault.VAULT_DIR`, same root as tasks/notes).
Add + look up — never silent-deletes — so both tools are safe in `_SAFE_TOOLS`.
FORGET-protected: contacts survive FORGET-ALL.

Local only — no Google Contacts scope is pulled (the current Google link is
read-only Gmail/Calendar). Every failure (empty/badly-formed spec, no match, I/O
error) returns an explicit spoken line — never a silent empty, never a traceback.
"""

from memory import vault
from tools import registry

_SEPARATORS = ("::", "|||", " - ", ":")


def _file():
    return vault.VAULT_DIR / "contacts.md"


def _split(spec: str) -> tuple[str, str]:
    for sep in _SEPARATORS:
        if sep in spec:
            name, _, detail = spec.partition(sep)
            return name.strip(), detail.strip()
    return spec.strip(), ""


def contact_add(spec: str) -> str:
    """Add a contact. Spec: 'NAME :: detail' (phone/email/note)."""
    spec = (spec or "").strip()
    if not spec:
        return ("Who should I add, sir? Say it like "
                "'Jane Doe :: jane@example.com'.")
    name, detail = _split(spec)
    if not name or not detail:
        return ("I need a name and a detail, sir — 'name :: phone or email'.")
    try:
        vault.VAULT_DIR.mkdir(parents=True, exist_ok=True)
        with _file().open("a", encoding="utf-8") as f:
            f.write(f"- {name} :: {detail}\n")
    except OSError as e:
        raise registry.ToolError(f"I couldn't save that contact, sir: {e}") from e
    return f"Saved {name} to your contacts, sir."


def contact_lookup(query: str) -> str:
    """Find contacts whose name or detail matches `query`."""
    query = (query or "").strip().lower()
    if not query:
        return "Who are you looking for, sir?"
    path = _file()
    if not path.exists():
        return "Your contacts are empty, sir — nothing saved yet."
    try:
        lines = [ln.strip()[2:] for ln in path.read_text(encoding="utf-8").splitlines()
                 if ln.strip().startswith("- ")]
    except OSError as e:
        raise registry.ToolError(f"I couldn't read your contacts, sir: {e}") from e
    hits = [ln for ln in lines if query in ln.lower()]
    if not hits:
        return f"I don't have a contact matching {query!r}, sir."
    return f"{len(hits)} match(es), sir: " + "; ".join(hits[:5]) + "."


registry.register("contact_add", contact_add,
                  description="Add a contact to the vault address book "
                              "(spec: 'name :: detail').")
registry.register("contact_lookup", contact_lookup,
                  description="Look up a contact in the vault address book.")
