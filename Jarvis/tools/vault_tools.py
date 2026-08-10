"""
Vault read tools — the fast lane's window into tier-three memory.

Registers local, ungated, file-only tools so the local model (qwen3 / Ollama) can
answer from the long-term vault WITHOUT escalating to the Claude API
(dispatch_vault_build.md §4). Everything here is `memory.vault` calls — plain file
I/O, no embeddings, no network — so a vault lookup can never trip the budgeted
smart lane. Read-only by design: capture/promote/write_output are NOT exposed to
the model here (those are driven by the notes/dispatch/curator paths).

Registered tools:
  vault_search(query)  -> names of matching notes
  vault_read(name)     -> a single note's contents
  vault_recall(query)  -> best-matching notes + their linked notes, concatenated
"""

from __future__ import annotations

from memory import vault
from tools import registry


def _vault_search(query: str) -> str:
    hits = vault.search(query or "")
    if not hits:
        return "Nothing in the vault matches that, sir."
    names = ", ".join(p.stem for p in hits[:8])
    return f"Vault notes matching {query!r}: {names}."


def _vault_read(name: str) -> str:
    try:
        return vault.read(name)
    except FileNotFoundError:
        return f"No vault note named {name!r}, sir."


def _vault_recall(query: str) -> str:
    text = vault.recall(query or "")
    return text or "Nothing in the vault matches that, sir."


registry.register("vault_search", _vault_search,
                  description="Search the long-term vault for notes matching a "
                              "keyword. Local file lookup; returns note names.")
registry.register("vault_read", _vault_read,
                  description="Read a single vault note by name or title.")
registry.register("vault_recall", _vault_recall,
                  description="Recall knowledge from the long-term vault: returns "
                              "the best-matching notes and their linked notes. Use "
                              "to answer from durable memory without searching the web.")
