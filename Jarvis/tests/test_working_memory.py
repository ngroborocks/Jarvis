"""
Working-memory budget tests (brain/memory_budget.py).

Pure-Python, no network, no Ollama: the summarizer and capture target are
injected, so both the summarize path and the truncation fallback are exercised
deterministically. Run from the code dir:
    python -m tests.test_working_memory

Asserts the three behaviours from the brief:
  - under the cap: no trim, messages untouched
  - over the cap: oldest turns summarized into vault/raw/, then dropped
  - model unavailable: plain-truncation fallback (no summary, nothing written)
  - the trim path NEVER touches journal.md or the wiki/outputs vault tiers
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from brain import memory_budget


def _use_temp_vault() -> Path:
    root = Path(tempfile.mkdtemp(prefix="jarvis_wm_test_"))
    vault.set_root(root)
    return root


def _convo(n_pairs: int) -> list[dict]:
    msgs = [{"role": "system", "content": "persona"}]
    for i in range(n_pairs):
        msgs.append({"role": "user", "content": f"user turn {i}"})
        msgs.append({"role": "assistant", "content": f"assistant turn {i}"})
    return msgs


def test_no_trim_under_cap():
    _use_temp_vault()
    msgs = _convo(2)
    before = [dict(m) for m in msgs]
    changed = memory_budget.maybe_trim(msgs, max_turns=5,
                                       summarizer=lambda t: "X", lock=None)
    assert changed is False, "trimmed while under the cap"
    assert msgs == before, "messages mutated while under the cap"
    print("ok  under-cap: no trim")


def test_trim_summarizes_to_vault():
    root = _use_temp_vault()
    msgs = _convo(10)                       # 20 conversation messages
    changed = memory_budget.maybe_trim(
        msgs, max_turns=3,
        summarizer=lambda turns: f"SUMMARY of {len(turns)} msgs", lock=None)
    assert changed is True, "did not trim while over the cap"
    # persona preserved, compact summary re-inserted, recent turns kept
    assert msgs[0]["content"] == "persona", "persona was dropped"
    assert msgs[1]["role"] == "system" and "SUMMARY" in msgs[1]["content"], \
        "summary message not inserted at the front of working memory"
    assert msgs[-1]["content"] == "assistant turn 9", "recent turn lost"
    assert len(msgs) == 1 + 1 + 6, f"unexpected length after trim: {len(msgs)}"
    assert all("user turn 0" not in m["content"] for m in msgs), \
        "oldest turn not dropped"
    # summary persisted to vault/raw/ — and ONLY raw/
    raws = list(vault.raw_dir().glob("*.md"))
    assert raws and any("SUMMARY" in p.read_text(encoding="utf-8") for p in raws), \
        "summary not written to vault/raw/"
    assert not list((root / "wiki").glob("*.md")), "trim wrote to wiki/"
    assert not list((root / "outputs").glob("*.md")), "trim wrote to outputs/"
    assert not list(root.rglob("journal.md")), "trim created/touched a journal"
    print("ok  over-cap: summarize oldest -> vault/raw/, drop turns")


def test_trim_truncation_fallback():
    root = _use_temp_vault()
    msgs = _convo(10)
    changed = memory_budget.maybe_trim(
        msgs, max_turns=3, summarizer=lambda turns: None, lock=None)
    assert changed is True, "fallback did not trim"
    assert msgs[0]["content"] == "persona"
    assert msgs[1]["content"] == "user turn 7", "truncation kept the wrong turns"
    assert msgs[-1]["content"] == "assistant turn 9"
    assert len(msgs) == 1 + 6, f"unexpected length after truncation: {len(msgs)}"
    # plain truncation writes NOTHING (the journal already holds every exchange)
    assert all("Earlier conversation summary" not in m.get("content", "")
               for m in msgs), "fallback inserted a summary it never made"
    wrote = list(root.rglob("*.md")) if root.exists() else []
    assert wrote == [], f"truncation fallback wrote files: {wrote}"
    print("ok  model-down: plain-truncation fallback, nothing written")


_TESTS = [test_no_trim_under_cap,
          test_trim_summarizes_to_vault,
          test_trim_truncation_fallback]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} WORKING-MEMORY TESTS PASSED")
