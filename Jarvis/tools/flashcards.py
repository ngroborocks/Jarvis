"""
Flashcards (Learning batch).

A spaced-review deck kept in the vault as a single Markdown note,
`vault/flashcards.md` (REUSES `memory/vault.VAULT_DIR`, same root as
tasks/notes/journal). Append + review — never silent-deletes — so both tools are
safe in `_SAFE_TOOLS`. FORGET-protected: the deck survives FORGET-ALL.

Every failure (empty/badly-formed spec, empty deck, I/O error) returns an
explicit spoken line — never a silent empty, never an uncaught traceback.
"""

import random

from memory import vault
from tools import registry

_SEPARATORS = ("::", "|||", " - ", "?")


def _file():
    return vault.VAULT_DIR / "flashcards.md"


def _split(spec: str) -> tuple[str, str]:
    """Split 'question :: answer' into (q, a). '?' keeps the question mark."""
    for sep in _SEPARATORS:
        if sep in spec:
            q, _, a = spec.partition(sep)
            q = q.strip()
            if sep == "?":
                q += "?"
            return q, a.strip()
    return spec.strip(), ""


def flashcard_add(spec: str) -> str:
    """Add a card. Spec: 'QUESTION :: ANSWER'."""
    spec = (spec or "").strip()
    if not spec:
        return ("Give me a question and answer, sir — like "
                "'capital of France :: Paris'.")
    q, a = _split(spec)
    if not q or not a:
        return ("I need both sides, sir — say it as 'question :: answer'.")
    try:
        vault.VAULT_DIR.mkdir(parents=True, exist_ok=True)
        with _file().open("a", encoding="utf-8") as f:
            f.write(f"- Q: {q} :: A: {a}\n")
    except OSError as e:
        raise registry.ToolError(
            f"I couldn't save that card, sir: {e}") from e
    return "Card added, sir."


def _cards() -> list[tuple[str, str]]:
    path = _file()
    if not path.exists():
        return []
    out = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if ln.startswith("- Q:") and ":: A:" in ln:
            q = ln[len("- Q:"):].split(":: A:")[0].strip()
            a = ln.split(":: A:")[1].strip()
            if q and a:
                out.append((q, a))
    return out


def flashcard_quiz(_: str | None = None) -> str:
    """Draw a random card for review (question, then answer)."""
    try:
        cards = _cards()
    except OSError as e:
        raise registry.ToolError(
            f"I couldn't read your deck, sir: {e}") from e
    if not cards:
        return ("Your flashcard deck is empty, sir — add one with "
                "'question :: answer'.")
    q, a = random.choice(cards)
    return f"Here's one from your {len(cards)}-card deck, sir: {q} … The answer is {a}."


registry.register("flashcard_add", flashcard_add,
                  description="Add a Q/A flashcard to the vault deck "
                              "(spec: 'question :: answer').")
registry.register("flashcard_quiz", flashcard_quiz,
                  description="Draw a random flashcard from the vault deck.")
