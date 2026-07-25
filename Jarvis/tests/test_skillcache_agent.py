"""Wiring proof for the TWO skillcache hook sites in brain/agent.py, plus the
flag-off (zero-import) guarantee.

The heavy seams (the local model, the tool registry) are stubbed: `ollama.chat`
is faked and `agent._execute` is replaced with a spy dispatcher, so we can assert
purely on control flow:
  - MISS  -> the model reasons normally, then record() is called (fresh success).
  - HIT   -> the model is NOT re-invoked for reasoning; the cached plan runs
             through _execute, then report_result() is called (not record).
  - failed replay -> report_result(entry_id, False).
  - flag OFF -> a turn runs with `skillcache` never imported.

Run: python -m tests.test_skillcache_agent
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO))


def _install_stubs(agent, ollama, lookup_return, execute_outcome="OBS opened, sir."):
    """Patch agent + ollama + skillcache.hook; return (spies, restore())."""
    import brain.llm as llm
    from skillcache import hook as sc

    saved = {
        "sc_on": agent._SKILLCACHE_ON,
        "small": agent._is_smalltalk,
        "live": agent._is_live_data_question,
        "smart": agent._wants_smart_lane,
        "exec": agent._execute,
        "chat": ollama.chat,
        "lookup": sc.lookup, "record": sc.record,
        "report": sc.report_result, "verify": sc.verify_success,
        "rec_ex": llm.record_exchange, "pub": llm._publish_stats,
    }
    spies = {"reasoning": 0, "wrapup": 0, "executed": [],
             "record": [], "report": []}

    agent._SKILLCACHE_ON = True
    agent._is_smalltalk = lambda t: False
    agent._is_live_data_question = lambda t: False
    agent._wants_smart_lane = lambda t: False

    def _fake_execute(name, args, **kw):
        spies["executed"].append((name, args))
        return execute_outcome
    agent._execute = _fake_execute

    _MODEL_CALLS = [{"function": {"name": "app_open", "arguments": {"name": "OBS"}}}]

    def _fake_chat(model=None, messages=None, tools=None, **kw):
        if tools is not None:
            spies["reasoning"] += 1
            return {"message": {"tool_calls": _MODEL_CALLS, "content": ""}}
        spies["wrapup"] += 1
        return {"message": {"content": "Done, sir."}}
    ollama.chat = _fake_chat

    sc.lookup = lambda utterance, ctx=None: lookup_return
    sc.record = lambda utterance, plan, verified=True, ctx=None: spies["record"].append(
        (utterance, plan, verified))
    sc.report_result = lambda entry_id, ok: spies["report"].append((entry_id, ok))
    # keep verify_success REAL — it must correctly read the outcome string
    llm.record_exchange = lambda *a, **k: None
    llm._publish_stats = lambda *a, **k: None

    def _restore():
        agent._SKILLCACHE_ON = saved["sc_on"]
        agent._is_smalltalk = saved["small"]
        agent._is_live_data_question = saved["live"]
        agent._wants_smart_lane = saved["smart"]
        agent._execute = saved["exec"]
        ollama.chat = saved["chat"]
        sc.lookup, sc.record = saved["lookup"], saved["record"]
        sc.report_result, sc.verify_success = saved["report"], saved["verify"]
        llm.record_exchange, llm._publish_stats = saved["rec_ex"], saved["pub"]
    return spies, _restore


def test_miss_reasons_then_records():
    import brain.agent as agent
    import ollama
    spies, restore = _install_stubs(agent, ollama, lookup_return=None)
    try:
        reply = agent.respond("open obs")
        assert spies["reasoning"] == 1, "miss must re-reason via the model"
        assert spies["executed"] == [("app_open", {"name": "OBS"})]
        assert len(spies["record"]) == 1, "fresh success must be recorded"
        assert spies["report"] == [], "no replay -> no report_result"
        assert reply  # spoke something
    finally:
        restore()
    print("ok miss_reasons_then_records")


def test_hit_replays_without_reasoning_then_reports():
    import brain.agent as agent
    import ollama
    hit = {"entry_id": 7,
           "calls": [{"function": {"name": "app_open", "arguments": {"name": "OBS"}}}]}
    spies, restore = _install_stubs(agent, ollama, lookup_return=hit)
    try:
        agent.respond("open obs")
        assert spies["reasoning"] == 0, "a HIT must NOT re-invoke the reasoning model"
        assert spies["executed"] == [("app_open", {"name": "OBS"})], "replay runs via _execute (#2)"
        assert spies["report"] == [(7, True)], "good replay -> report_result(ok=True)"
        assert spies["record"] == [], "a replay is not re-recorded"
    finally:
        restore()
    print("ok hit_replays_without_reasoning_then_reports")


def test_failed_replay_reports_false():
    import brain.agent as agent
    import ollama
    hit = {"entry_id": 7,
           "calls": [{"function": {"name": "app_open", "arguments": {"name": "OBS"}}}]}
    spies, restore = _install_stubs(agent, ollama, lookup_return=hit,
                                    execute_outcome="(failed: window not found)")
    try:
        agent.respond("open obs")
        assert spies["report"] == [(7, False)], "failed replay -> report_result(ok=False)"
        assert spies["record"] == []
    finally:
        restore()
    print("ok failed_replay_reports_false")


# --- flag-off proof: run in a fresh subprocess so module state is pristine ------
_FLAGOFF_CHILD = r'''
import os, sys
sys.path.insert(0, r"{repo}")
os.environ["JARVIS_SKILLCACHE"] = "0"          # force OFF regardless of .env
import brain.agent as agent, brain.llm as llm, ollama
assert agent._SKILLCACHE_ON is False, "flag must parse OFF"
assert "skillcache" not in sys.modules, "skillcache imported at module load!"
agent._is_smalltalk = lambda t: False
agent._is_live_data_question = lambda t: False
agent._wants_smart_lane = lambda t: False
agent._execute = lambda name, args, **kw: "OBS opened, sir."
llm.record_exchange = lambda *a, **k: None
llm._publish_stats = lambda *a, **k: None
def _chat(model=None, messages=None, tools=None, **kw):
    if tools is not None:
        return {{"message": {{"tool_calls": [{{"function": {{"name": "app_open", "arguments": {{"name": "OBS"}}}}}}], "content": ""}}}}
    return {{"message": {{"content": "Done, sir."}}}}
ollama.chat = _chat
agent.respond("open obs")
assert "skillcache" not in sys.modules, "skillcache imported on the hot path with flag OFF!"
print("FLAGOFF_OK")
'''


def test_flag_off_no_skillcache_import():
    child = _FLAGOFF_CHILD.format(repo=str(_REPO))
    proc = subprocess.run([sys.executable, "-c", child],
                          capture_output=True, text=True, cwd=str(_REPO))
    out = proc.stdout + proc.stderr
    assert "FLAGOFF_OK" in proc.stdout, f"flag-off child failed:\n{out}"
    print("ok flag_off_no_skillcache_import")


_TESTS = [test_miss_reasons_then_records,
          test_hit_replays_without_reasoning_then_reports,
          test_failed_replay_reports_false,
          test_flag_off_no_skillcache_import]


if __name__ == "__main__":
    fails = 0
    for t in _TESTS:
        try:
            t()
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"FAIL {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(_TESTS) - fails}/{len(_TESTS)} passed")
    sys.exit(1 if fails else 0)
