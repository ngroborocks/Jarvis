"""
Communication batch (remaining) tests — contacts + wiring + deferred send.

Offline; vault pointed at a temp dir. Failure paths tested explicitly. Run:
    python -m tests.test_skills_comm2
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap, contacts  # noqa: F401
from skills import registry as skill_registry


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_comm2_")))


def test_contact_validation_and_empty_lookup():
    _temp_vault()
    assert "Who should I add" in contacts.contact_add("")
    assert "name and a detail" in contacts.contact_add("just-a-name")
    assert "empty" in contacts.contact_lookup("jane")
    assert "looking for" in contacts.contact_lookup("")
    print("ok  contacts: add validation + empty/blank lookup -> spoken lines")


def test_contact_roundtrip_and_no_match():
    _temp_vault()
    assert "Saved Jane Doe" in contacts.contact_add("Jane Doe :: jane@example.com")
    contacts.contact_add("Bob :: 555-1234")
    out = contacts.contact_lookup("jane")
    assert "jane@example.com" in out and "1 match" in out
    assert "don't have a contact matching" in contacts.contact_lookup("zzznone")
    print("ok  contacts: add + lookup match + explicit no-match")


def test_comm2_wiring_and_deferred_send():
    bootstrap.register_all()
    disc = skill_registry.discover()
    assert disc["contacts"].tools == ("contact_add", "contact_lookup")
    assert disc["meeting-notes"].tools == ("note_add", "note_read",
                                           "transcribe_file")
    assert disc["messaging"].tools == ("app_open",)
    for s in ("contacts", "meeting-notes", "messaging"):
        for t in disc[s].tools:
            assert registry.get(t) is not None, f"{s}: {t} missing"
    from brain import agent
    for t in ("contact_add", "contact_lookup"):
        assert not registry.get(t).gated and t in agent._SAFE_TOOLS
    # messaging send is deferred; no send tool exists.
    assert "DEFERRED" in disc["messaging"].load()
    assert registry.get("discord_send") is None
    print("ok  comm2 wired; contacts safe; messaging send deferred")


_TESTS = [
    test_contact_validation_and_empty_lookup,
    test_contact_roundtrip_and_no_match,
    test_comm2_wiring_and_deferred_send,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} COMMUNICATION-2 BATCH TESTS PASSED")
