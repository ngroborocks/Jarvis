"""
Dispatch-log tests (Task 3). Fully offline; vault pointed at a temp dir so
nothing writes to the real vault. Confirms: exact schema, append-only, writes to
the vault dispatch_log (NOT the journal), JSON-string + dict inputs, failure
path, and that the append tool is local/ungated and never reaches a gated tool.
Run:  python -m tests.test_dispatch_log
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry
from dispatch import log as dlog


def _temp_vault() -> Path:
    root = Path(tempfile.mkdtemp(prefix="jarvis_dlog_"))
    vault.set_root(root)
    return root


def test_record_has_exact_schema():
    rec = dlog.make_record("turn the lights down", "smart_home",
                           confidence=0.42, alternatives_considered=["scene"],
                           tool_calls_made=["smart_home"], model_id="m14b")
    assert tuple(rec.keys()) == dlog.SCHEMA, rec.keys()
    assert rec["raw_request"] == "turn the lights down"
    assert rec["outcome_placeholder"] == dlog.OUTCOME_UNLABELLED
    assert rec["model_id"] == "m14b"
    print("ok  record carries exactly the 8 schema fields")


def test_append_writes_to_vault_not_journal():
    root = _temp_vault()
    dlog.dispatch_log_append(dlog.make_record("what's the time", "chat"))
    # Lands under vault/dispatch_log/, NOT journal.md or vault/raw.
    files = list((root / "dispatch_log").glob("*.jsonl"))
    assert files, "no dispatch_log shard written"
    assert not (root / "journal.md").exists(), "must not touch the journal"
    # And it did not leak into the journal-style raw notes either.
    assert not list((root / "raw").glob("*.md")), "must not write vault/raw notes"
    recs = dlog.read_records()
    assert len(recs) == 1 and recs[0]["chosen_skill"] == "chat"
    print("ok  append writes to vault/dispatch_log/, separate from the journal")


def test_append_only_accumulates():
    _temp_vault()
    for i in range(3):
        dlog.dispatch_log_append(dlog.make_record(f"req {i}", "chat"))
    recs = dlog.read_records()
    assert len(recs) == 3, "append-only log should accumulate every record"
    assert [r["raw_request"] for r in recs] == ["req 0", "req 1", "req 2"]
    print("ok  append-only: records accumulate, never overwritten")


def test_accepts_json_string_and_normalises():
    _temp_vault()
    payload = json.dumps({"raw_request": "hi", "chosen_skill": "chat",
                          "junk_key": "dropped"})
    dlog.dispatch_log_append(payload)
    rec = dlog.read_records()[-1]
    assert tuple(rec.keys()) == dlog.SCHEMA          # extra key dropped
    assert "junk_key" not in rec
    print("ok  append accepts a JSON string + coerces to the exact schema")


def test_bad_input_is_explicit_error():
    _temp_vault()
    for bad in ("{not json", 12345):
        try:
            dlog.dispatch_log_append(bad)
            assert False, "expected ToolError"
        except registry.ToolError:
            pass
    print("ok  malformed record -> explicit ToolError, never a silent drop")


def test_tool_is_local_ungated_and_never_gated():
    from tools import bootstrap
    bootstrap.register_all()                          # ensure registry populated
    import dispatch.log  # noqa: F811  (registers the tool on import)
    t = registry.get("dispatch_log_append")
    assert t is not None, "dispatch_log_append not registered"
    assert t.gated is False, "dispatch_log append must be ungated/local"
    # It must be runnable WITHOUT allow_gated (proves it isn't gated)...
    _temp_vault()
    out = registry.run("dispatch_log_append",
                       dlog.make_record("ping", "chat"))
    assert "logged" in out
    # ...and its source must not call registry.run (can't reach a gated action).
    import inspect
    src = inspect.getsource(dlog.dispatch_log_append) + inspect.getsource(dlog._normalise)
    assert "registry.run" not in src, "log tool must never invoke another tool"
    print("ok  dispatch_log_append is local, ungated, and cannot reach a gated tool")


_TESTS = [
    test_record_has_exact_schema,
    test_append_writes_to_vault_not_journal,
    test_append_only_accumulates,
    test_accepts_json_string_and_normalises,
    test_bad_input_is_explicit_error,
    test_tool_is_local_ungated_and_never_gated,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} DISPATCH-LOG TESTS PASSED")
