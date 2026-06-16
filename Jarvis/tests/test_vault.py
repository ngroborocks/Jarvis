"""
Vault tests — tier-three long-term memory (dispatch_vault_build.md §Tests).

Pure-Python, no external services, no network. Run from the code dir:
    python -m tests.test_vault

Covers all 8 required cases:
  1. round-trip capture()        5. link traversal linked()
  2. promote() + wikilinks       6. FORGET-ALL isolation
  3. write_output() linked note  7. guarded PURGE
  4. search() (+ zero network)   8. fast-lane read, NO API escalation
"""

import os
import socket
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

# Make the code dir importable when run directly.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault


def _use_temp_vault() -> Path:
    """Point the vault at a throwaway dir so tests never touch the real vault."""
    root = Path(tempfile.mkdtemp(prefix="jarvis_vault_test_"))
    vault.set_root(root)
    return root


def _snapshot(root) -> dict[str, bytes]:
    root = Path(root)
    if not root.exists():
        return {}
    return {str(p.relative_to(root)): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


@contextmanager
def _forbid_network():
    """Make ANY socket creation an error, proving a block does zero network I/O."""
    real = socket.socket

    class _NoNet(socket.socket):
        def __init__(self, *a, **k):
            raise AssertionError("network/socket use where none is allowed!")

    socket.socket = _NoNet
    try:
        yield
    finally:
        socket.socket = real


# --- 1. round-trip -----------------------------------------------------------
def test_capture_round_trip():
    _use_temp_vault()
    p = vault.capture("hello world from the raw tier", title="Greeting")
    assert p.exists(), "capture() did not create a file"
    assert p.parent == vault.raw_dir(), f"capture wrote outside raw/: {p}"
    assert "hello world from the raw tier" in p.read_text(encoding="utf-8")
    print("ok  1 capture round-trip")


# --- 2. promote + working wikilinks ------------------------------------------
def test_promote_inserts_wikilinks():
    _use_temp_vault()
    target = vault.capture("Fruit facts live here.", title="Fruit")
    target_w = vault.promote(target)                 # move the link target to wiki too
    raw = vault.capture("Raw note about apples.", title="Apples")
    wiki = vault.promote(raw, links=["Fruit"])
    assert wiki.parent == vault.wiki_dir(), f"promote wrote outside wiki/: {wiki}"
    assert not raw.exists(), "promote() left the raw original behind (should move)"
    text = wiki.read_text(encoding="utf-8")
    assert "[[Fruit]]" in text, "promote() did not insert the wikilink"
    # the inserted wikilink actually resolves
    assert target_w in vault.linked(wiki), "inserted [[Fruit]] does not resolve"
    print("ok  2 promote + working wikilinks")


# --- 3. write_output linked note ---------------------------------------------
def test_write_output_linked():
    _use_temp_vault()
    idx = vault.capture("Index of jobs.", title="Index")
    idx_w = vault.promote(idx)
    out = vault.write_output("Job Report", "Body of the finished report.",
                             links=["Index"])
    assert out.parent == vault.outputs_dir(), f"write_output outside outputs/: {out}"
    text = out.read_text(encoding="utf-8")
    assert "Body of the finished report." in text
    assert "[[Index]]" in text
    assert idx_w in vault.linked(out), "write_output link does not resolve"
    print("ok  3 write_output linked note")


# --- 4. search (filename + body), zero network -------------------------------
def test_search_and_no_network():
    _use_temp_vault()
    vault.capture("apples and oranges in the body", title="Fruit Note")
    with _forbid_network():
        by_name = vault.search("fruit-note")         # filename match
        by_body = vault.search("oranges")            # body match
        miss = vault.search("zzzz-not-present")
    assert by_name, "search() found nothing by filename"
    assert by_body, "search() found nothing by body keyword"
    assert miss == [], "search() returned hits for a miss"
    print("ok  4 search (filename+body) with zero network")


# --- 5. link traversal -------------------------------------------------------
def test_linked_traversal():
    _use_temp_vault()
    b = vault.capture("Body of B.", title="Note B")
    a = vault.capture("This refers to [[Note B]] for detail.", title="Note A")
    resolved = vault.linked(a)
    assert b in resolved, f"linked() did not resolve [[Note B]] -> {resolved}"
    print("ok  5 link traversal")


# --- 6. FORGET-ALL isolation -------------------------------------------------
def test_forget_all_isolation():
    """A real FORGET-ALL (brain.llm.forget) clears working memory only; the vault
    and journal.md are untouched. forget_guard makes that guarantee explicit."""
    _use_temp_vault()
    vault.capture("durable knowledge that must survive FORGET", title="Durable")
    from memory import forget_guard
    import state

    vault_before = _snapshot(vault.VAULT_DIR)
    journal = Path(state.JOURNAL)
    journal_before = journal.read_bytes() if journal.exists() else None

    # Seed + wipe working memory exactly as the kill switch does.
    try:
        from brain import llm
        llm.messages[:] = [{"role": "system", "content": "persona"},
                           {"role": "user", "content": "hi"},
                           {"role": "assistant", "content": "hello sir"}]
        llm.forget()
        assert len(llm.messages) == 1, "FORGET did not clear working memory"
        llm.messages[:] = [{"role": "system", "content": "persona"}]   # tidy up
    except ModuleNotFoundError as e:
        print(f"    (note: skipped live llm.forget, dep missing: {e})")

    # Vault + journal must be byte-identical after a FORGET-ALL.
    assert _snapshot(vault.VAULT_DIR) == vault_before, "FORGET touched the vault!"
    journal_after = journal.read_bytes() if journal.exists() else None
    assert journal_after == journal_before, "FORGET touched journal.md!"

    # And the guard explicitly protects vault + journal but not scratch paths.
    assert forget_guard.is_forget_protected(vault.VAULT_DIR)
    assert forget_guard.is_forget_protected(state.JOURNAL)
    assert not forget_guard.is_forget_protected(
        os.path.join(tempfile.gettempdir(), "some_scratch_file.txt"))
    print("ok  6 FORGET-ALL isolation (vault + journal survive)")


# --- 7. guarded PURGE --------------------------------------------------------
def test_guarded_purge():
    _use_temp_vault()
    vault.capture("about to be purged", title="Doomed")
    assert vault.VAULT_DIR.exists()
    # An unconfirmed purge is a no-op — only the guarded path may delete.
    assert vault.purge(confirm=False) is False
    assert vault.VAULT_DIR.exists(), "unconfirmed purge deleted the vault!"
    # The guarded PURGE (and only it) removes the vault.
    assert vault.purge(confirm=True) is True
    assert not vault.VAULT_DIR.exists(), "guarded purge did not remove the vault"
    print("ok  7 guarded PURGE")


# --- 8. fast-lane read, no API escalation ------------------------------------
def test_fast_lane_no_escalation():
    """A fast-lane vault query (the registered vault_recall tool) answers from
    files alone and must NEVER call the Claude smart-lane / API client."""
    _use_temp_vault()
    vault.capture("The meaning of life is 42.", title="Meaning")

    import tools.vault_tools  # noqa: F401  (registers the read tools)
    from tools import registry

    # Forbid the API path: monkeypatch the smart-lane Claude caller to explode.
    import brain.agent as agent
    api_called = {"hit": False}
    orig_ask = agent._ask_claude

    def _boom(*a, **k):
        api_called["hit"] = True
        raise AssertionError("fast-lane vault read escalated to the API!")

    agent._ask_claude = _boom
    try:
        with _forbid_network():
            out = registry.run("vault_recall", "Meaning")
    finally:
        agent._ask_claude = orig_ask

    assert "42" in out, f"vault_recall did not return the note: {out!r}"
    assert api_called["hit"] is False, "the API client was invoked on a vault read"
    print("ok  8 fast-lane read, no API escalation")


_TESTS = [
    test_capture_round_trip,
    test_promote_inserts_wikilinks,
    test_write_output_linked,
    test_search_and_no_network,
    test_linked_traversal,
    test_forget_all_isolation,
    test_guarded_purge,
    test_fast_lane_no_escalation,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} VAULT TESTS PASSED")
