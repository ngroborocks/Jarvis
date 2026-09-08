"""
brain/agent._schemas() tool-RAG hook — proves the protected-file change is
inert with the flag off and only narrows the list when it is on. Fully
offline: a toy embedder is injected into tools.tool_rag and the index is
built into a temp path, so no Ollama is touched. Run:
    python -m tests.test_agent_tool_rag
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.pop("JARVIS_TOOL_RAG", None)
os.environ.pop("JARVIS_TOOL_RAG_K", None)
os.environ.pop("JARVIS_TOOL_RAG_CORE", None)
os.environ["JARVIS_TOOL_INDEX"] = str(Path(tempfile.mkdtemp()) / "tool_index.npz")

import numpy as np  # noqa: E402

from tools import bootstrap, tool_rag  # noqa: E402
from brain import agent  # noqa: E402

bootstrap.register_all()
NAMES = [c["name"] for c in tool_rag.catalog()]


def _toy_embed(text: str):
    v = np.zeros(len(NAMES) + 1, dtype=np.float32)
    t = text.lower()
    for i, n in enumerate(NAMES):
        if t.startswith(n + ":") or f" {n.replace('_', ' ')} " in f" {t} ":
            v[i] = 1.0
    v[-1] = 0.05
    return v


tool_rag._default_embedder = _toy_embed          # inject; no network
tool_rag.get_index(force=True)


def _names(schemas):
    return [s["function"]["name"] for s in schemas]


def test_flag_off_hook_is_byte_for_byte_inert():
    assert tool_rag.enabled() is False
    base = agent._schemas(False)
    assert _names(agent._schemas(False, "note add this and file search that")) == _names(base)
    assert _names(agent._schemas(False, None)) == _names(base)
    assert len(base) == len(agent._SAFE_TOOLS)
    with_search = agent._schemas(True, "search the web for x")
    assert _names(with_search) == _names(agent._schemas(True))
    assert _names(with_search)[-3:] == ["web_search", "ask_grok", "ask_gemini"]
    print(f"ok  JARVIS_TOOL_RAG off: _schemas() unchanged ({len(base)} tools; search gate intact)")


def test_flag_on_narrows_keeps_core_and_search_gate():
    os.environ["JARVIS_TOOL_RAG"] = "1"
    os.environ["JARVIS_TOOL_RAG_K"] = "4"
    try:
        full = _names(agent._schemas(False))
        got = _names(agent._schemas(False, "note add this"))
        assert "note_add" in got and set(tool_rag.DEFAULT_CORE) <= set(got)
        assert len(got) < len(full) and len(got) <= 4 + len(tool_rag.DEFAULT_CORE)
        assert got == [n for n in full if n in got], "order preserved"
        # no user text -> hook skipped -> full list (the retry path always passes it)
        assert _names(agent._schemas(False)) == full
        # rule #6 gate: search schemas attached only when search_ok, and they survive the filter
        got_s = _names(agent._schemas(True, "note add this"))
        assert got_s[-3:] == ["web_search", "ask_grok", "ask_gemini"]
        assert "web_search" not in _names(agent._schemas(False, "search the web"))
        # embedder failure -> full list back (fail-open), never a shrunken/empty set
        saved = tool_rag._default_embedder
        tool_rag._default_embedder = lambda t: None
        try:
            assert _names(agent._schemas(False, "note add this")) == full
        finally:
            tool_rag._default_embedder = saved
    finally:
        os.environ.pop("JARVIS_TOOL_RAG", None)
        os.environ.pop("JARVIS_TOOL_RAG_K", None)
    print("ok  JARVIS_TOOL_RAG on: narrowed to top-k + core, order kept, search gate kept, fail-open")


if __name__ == "__main__":
    test_flag_off_hook_is_byte_for_byte_inert()
    test_flag_on_narrows_keeps_core_and_search_gate()
    print("\nALL AGENT_TOOL_RAG TESTS PASSED")
