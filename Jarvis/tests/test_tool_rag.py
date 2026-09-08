"""
Tool-retrieval RAG tests (tools.tool_rag) — fully offline: a toy embedder
that keys on tool names, a temp index path, no Ollama. Run:
    python -m tests.test_tool_rag

Proves: the index is built from the live registry, persisted, reloaded, and
rebuilt when the registry hash changes; retrieval returns the top-k by
cosine; the core set is always unioned in; filter_schemas is a no-op with
the flag off, fail-open when no embedding is available, preserves order,
keeps un-indexed (gated search) schemas, and never returns an empty list;
k is configurable by env; and no example invocation duplicates a
golden-holdout prompt (contamination guard).
"""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.pop("JARVIS_TOOL_RAG", None)
os.environ.pop("JARVIS_TOOL_RAG_K", None)
os.environ.pop("JARVIS_TOOL_RAG_CORE", None)
TMP = Path(tempfile.mkdtemp())
os.environ["JARVIS_TOOL_INDEX"] = str(TMP / "tool_index.npz")

import numpy as np  # noqa: E402

from tools import bootstrap, registry, tool_rag  # noqa: E402

bootstrap.register_all()
CAT = tool_rag.catalog()
NAMES = [c["name"] for c in CAT]


def _toy_embed(text: str):
    """One dim per indexed tool; a document lights its own dim, a query lights
    the dims of every tool name (underscore->space) it mentions."""
    v = np.zeros(len(NAMES) + 1, dtype=np.float32)
    t = text.lower()
    for i, n in enumerate(NAMES):
        if t.startswith(n + ":") or f" {n.replace('_', ' ')} " in f" {t} ":
            v[i] = 1.0
    v[-1] = 0.05
    return v


def _schemas(names):
    return [{"type": "function", "function": {"name": n, "description": n, "parameters": {}}}
            for n in names]


def test_catalog_docs_and_hash():
    assert len(CAT) >= 45 and all(not c["gated"] for c in CAT)
    assert "web_search" not in NAMES                     # gated -> never indexed
    na = next(c for c in CAT if c["name"] == "note_add")
    assert "note_add(text: string)" in na["doc"] and "Example requests" in na["doc"]
    h1 = tool_rag.registry_hash(CAT)
    changed = [dict(c, description=c["description"] + " x") if c["name"] == "note_add" else c
               for c in CAT]
    assert tool_rag.registry_hash(changed) != h1 and tool_rag.registry_hash(list(reversed(CAT))) == h1
    print(f"ok  catalogue: {len(CAT)} ungated tools with docs; hash is order-free, content-sensitive")


def test_index_build_persist_reload_and_auto_rebuild():
    path = Path(os.environ["JARVIS_TOOL_INDEX"])
    idx = tool_rag.get_index(embedder=_toy_embed, force=True)
    assert idx is not None and path.exists() and idx.names == NAMES
    assert idx.vecs.shape == (len(NAMES), len(NAMES) + 1)
    assert np.allclose(np.linalg.norm(idx.vecs, axis=1), 1.0, atol=1e-5)
    tool_rag._INDEX = None                                # fresh process
    calls = []

    def counting(text):
        calls.append(text)
        return _toy_embed(text)

    again = tool_rag.get_index(embedder=counting)
    assert again is not None and again.digest == idx.digest
    assert calls == [], "a matching persisted index must not re-embed"
    # registry change -> hash mismatch -> automatic rebuild
    tool_rag._INDEX = None
    cat2 = [dict(c, doc=c["doc"] + " (v2)") if c["name"] == "note_add" else c for c in CAT]
    rebuilt = tool_rag.get_index(embedder=counting, cat=cat2)
    assert rebuilt.digest == tool_rag.registry_hash(cat2) != idx.digest
    assert len(calls) == len(NAMES), "rebuild embeds every tool once"
    tool_rag._INDEX = None
    assert tool_rag.get_index(embedder=lambda t: None, force=True) is None
    print("ok  index: build -> save -> reload without re-embedding; hash change rebuilds; no embedding -> None")


def test_retrieve_top_k_and_core_union():
    idx = tool_rag.get_index(embedder=_toy_embed, force=True)
    hits = tool_rag.retrieve("please note add this and also file search for it", k=3,
                             embedder=_toy_embed, index=idx)
    names = [n for n, _ in hits]
    assert len(hits) == 3 and set(names[:2]) == {"note_add", "file_search"}
    assert hits[0][1] > hits[2][1]
    sel = tool_rag.select("note add this", k=2, embedder=_toy_embed, index=idx)
    assert "note_add" in sel["retrieved"] and set(tool_rag.DEFAULT_CORE) <= sel["offered"]
    assert sel["k"] == 2 and sel["available"] is True
    os.environ["JARVIS_TOOL_RAG_K"] = "5"
    os.environ["JARVIS_TOOL_RAG_CORE"] = "self_check,obs_scene"
    try:
        assert tool_rag.k_default() == 5 and tool_rag.core() == ("self_check", "obs_scene")
        sel = tool_rag.select("note add this", embedder=_toy_embed, index=idx)
        assert len(sel["retrieved"]) == 5 and {"self_check", "obs_scene"} <= sel["offered"]
    finally:
        os.environ.pop("JARVIS_TOOL_RAG_K", None)
        os.environ.pop("JARVIS_TOOL_RAG_CORE", None)
    assert tool_rag.k_default() == tool_rag.DEFAULT_K == 24   # measured: first k with >=95 % recall
    print("ok  retrieve: top-k by cosine; select unions the core set; k / core configurable by env")


def test_filter_schemas_flag_off_fail_open_order_and_unindexed_kept():
    idx = tool_rag.get_index(embedder=_toy_embed, force=True)
    all_s = _schemas(NAMES + ["web_search"])
    # flag off -> untouched (same object)
    assert tool_rag.enabled() is False
    assert tool_rag.filter_schemas("note add this", all_s, embedder=_toy_embed, index=idx) is all_s
    os.environ["JARVIS_TOOL_RAG"] = "1"
    try:
        out = tool_rag.filter_schemas("note add this", all_s, k=3, embedder=_toy_embed, index=idx)
        got = [s["function"]["name"] for s in out]
        assert "note_add" in got and set(tool_rag.DEFAULT_CORE) <= set(got)
        assert "web_search" in got, "un-indexed (gated, turn-attached) schema must survive"
        assert len(got) <= 3 + len(tool_rag.DEFAULT_CORE) + 1
        assert got == [n for n in NAMES + ["web_search"] if n in got], "order preserved"
        # no embedding -> full set back (fail-open), never empty
        assert tool_rag.filter_schemas("x", all_s, embedder=lambda t: None, index=idx) is all_s
        # no index -> full set back
        tool_rag._INDEX = None
        assert tool_rag.filter_schemas("x", all_s, embedder=lambda t: None) is all_s
        # a query matching nothing still offers the core set + un-indexed, or falls open
        out = tool_rag.filter_schemas("zzz qqq", all_s, k=1, embedder=_toy_embed, index=idx)
        assert out, "must never be empty"
        assert tool_rag.filter_schemas("x", [], embedder=_toy_embed, index=idx) == []
    finally:
        os.environ.pop("JARVIS_TOOL_RAG", None)
    # force=True works with the flag off (the eval harness uses it)
    out = tool_rag.filter_schemas("file search for it", all_s, k=2, embedder=_toy_embed,
                                  index=idx, force=True)
    assert "file_search" in [s["function"]["name"] for s in out] and len(out) < len(all_s)
    print("ok  filter_schemas: no-op when off; fail-open; order kept; gated search kept; never empty")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split() and " ".join(re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split())


def test_examples_do_not_duplicate_holdout_prompts():
    excl = Path(__file__).resolve().parents[2] / "training" / "eval" / "holdout_exclusion.json"
    if not excl.exists():
        print("skip  holdout_exclusion.json not present")
        return
    def _strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for k, v in x.items():
                yield from _strings(k)
                yield from _strings(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                yield from _strings(v)

    hold = {_norm(p) for p in _strings(json.loads(excl.read_text(encoding="utf-8")))}
    golden = excl.with_name("golden_holdout.jsonl")
    if golden.exists():
        hold |= {_norm(json.loads(l)["prompt"]) for l in golden.read_text(encoding="utf-8").splitlines()
                 if l.strip()}
    assert len(hold) >= 150, f"holdout prompt set unexpectedly small: {len(hold)}"
    dupes = [(t, e) for t, exs in tool_rag.EXAMPLES.items() for e in exs if _norm(e) in hold]
    assert not dupes, f"example invocations duplicate holdout prompts: {dupes}"
    # every MODEL-FACING tool (brain.agent._SAFE_TOOLS, read-only) has examples;
    # the other registered tools are indexed on description alone
    from brain import agent as _agent
    missing = [n for n in _agent._SAFE_TOOLS if n not in tool_rag.EXAMPLES]
    assert not missing, f"model-facing tools without examples: {missing}"
    print(f"ok  {sum(len(v) for v in tool_rag.EXAMPLES.values())} examples, none in the "
          f"{len(hold)}-prompt holdout exclusion list; every model-facing tool has examples")


if __name__ == "__main__":
    test_catalog_docs_and_hash()
    test_index_build_persist_reload_and_auto_rebuild()
    test_retrieve_top_k_and_core_union()
    test_filter_schemas_flag_off_fail_open_order_and_unindexed_kept()
    test_examples_do_not_duplicate_holdout_prompts()
    print("\nALL TOOL_RAG TESTS PASSED")
