"""
Decision-trace v1 tests (Phase 0). Fully offline; the vault is pointed at a temp
dir so nothing writes to the real one, and no model is ever called.

Covers the four things the operator asked to be confirmed:
  a. route_reason carries the matcher that fired, never just the lane label
  b. tools_offered NAMES + count are logged per turn
  c. one turn_id joins all four sinks
  d. post-STT normalization is a real stage, and the four wake-strippers'
     disagreement is visible

Plus the invariants that keep it safe: no-op outside a turn, fail-soft on bad
input, contextvar isolation, per-step latency, honesty verdict + marker, the
untruncated payload sidecar, and the cross-turn confirm-gate back-reference.

Run:  python -m tests.test_dtrace
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Point the vault at a temp dir BEFORE anything resolves it.
_TMP = tempfile.mkdtemp(prefix="jarvis_dtrace_test_")
os.environ["JARVIS_VAULT_DIR"] = _TMP

from memory import vault                                     # noqa: E402
vault.VAULT_DIR = Path(_TMP)

from dispatch import dtrace, honesty, trace                  # noqa: E402
from dispatch import log as dlog                             # noqa: E402
from tools import confirm, registry                          # noqa: E402
from voice import normalize                                  # noqa: E402


def _reset():
    dtrace.abandon()


# --- lifecycle / safety -------------------------------------------------------

def test_noop_outside_a_turn():
    """Every entry point must be inert with no turn open — this is what keeps
    imports, tests and background threads free of side effects."""
    _reset()
    assert dtrace.turn_id() is None
    assert dtrace.active() is False
    assert dtrace.finish() is None
    assert dtrace.add_step(tool="x") is None
    assert dtrace.payload("k", {"a": 1}) is None
    dtrace.record("route", because="ignored")        # must not raise
    dtrace.annotate_step(foo=1)
    dtrace.set_config(brain_model="x")
    print("ok  every entry point is a no-op outside a turn")


def test_begin_finish_writes_one_row():
    _reset()
    tid = dtrace.begin()
    assert tid and dtrace.active()
    row = dtrace.finish(lane="chat", outcome="success")
    trace.flush()
    assert row["turn_id"] == tid
    assert row["lane"] == "chat" and row["outcome"] == "success"
    assert isinstance(row["total_ms"], int)
    assert dtrace.active() is False, "finish must close the turn"
    path = dtrace.trace_file()
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert json.loads(lines[-1])["turn_id"] == tid
    print("ok  begin/finish writes exactly one joinable row")


def test_unrun_stages_are_null_not_missing():
    """A null stage means "did not happen"; a MISSING key would be
    indistinguishable from "happened but unlogged" — the exact ambiguity this
    whole module exists to remove."""
    _reset()
    dtrace.begin()
    dtrace.record("stt", raw="hello")
    row = dtrace.finish()
    for stage in dtrace.STAGES:
        assert stage in row, f"{stage} key must always be present"
    assert row["stt"] is not None
    assert row["model"] is None and row["tts"] is None
    print("ok  stages that did not run are explicit nulls, never absent keys")


def test_turn_id_is_filesystem_safe():
    """It names the payload sidecar directory, so it cannot contain ':'."""
    _reset()
    tid = dtrace.begin()
    dtrace.finish()
    assert ":" not in tid and "/" not in tid and "\\" not in tid
    print("ok  turn_id is filesystem-safe (it names a directory)")


def test_bad_values_do_not_break_a_row():
    """Fail-soft: an unserialisable value must degrade, never raise."""
    _reset()
    dtrace.begin()

    class Nasty:
        def __repr__(self):
            raise RuntimeError("boom")

    dtrace.record("route", weird=Nasty(), deep={"a": {"b": {"c": {"d": {"e": {"f": 1}}}}}})
    row = dtrace.finish()
    assert row is not None and row["route"] is not None
    json.dumps(row)                      # must be serialisable
    print("ok  unserialisable values degrade instead of raising")


def test_long_strings_are_capped():
    _reset()
    dtrace.begin()
    dtrace.record("reply", text="x" * 9000, because="y" * 3000)
    row = dtrace.finish()
    assert len(row["reply"]["text"]) <= dtrace._MAX_STR + 1
    assert len(row["reply"]["because"]) <= dtrace._MAX_BECAUSE
    print("ok  oversized strings are capped so a row stays bounded")


def test_step_cap():
    _reset()
    dtrace.begin()
    for i in range(dtrace._MAX_STEPS + 25):
        dtrace.add_step(tool=f"t{i}")
    row = dtrace.finish()
    assert len(row["steps"]) == dtrace._MAX_STEPS
    print(f"ok  steps capped at {dtrace._MAX_STEPS} — a confused turn can't grow a row")


# --- (c) one turn_id joins all four sinks ------------------------------------

def test_turn_id_joins_all_four_sinks():
    _reset()
    tid = dtrace.begin()

    smart = trace.make_record(heard="h", lane="desktop", route_reason="r",
                              model="m", tool_calls=[], spoken_reply="s")
    plan = trace.make_planner_record(subgoal="sg", screen_state_summary="scr",
                                     action="a", real_result="r", progressed=True)
    disp = dlog.make_record("raw", "app_open")

    assert smart["turn_id"] == tid, "smartlane.jsonl must carry the join key"
    assert plan["turn_id"] == tid, "planner.jsonl must carry the join key"
    assert disp["turn_id"] == tid, "dispatch_log must carry the join key"
    assert tuple(disp.keys()) == dlog.SCHEMA, "dispatch_log schema stays exact"
    row = dtrace.finish()
    assert row["turn_id"] == tid
    print("ok  (c) one turn_id joins decisions + smartlane + planner + dispatch_log")


def test_sinks_carry_null_turn_id_outside_a_turn():
    """The join key must be None, not a crash, when no turn is open — the
    dispatcher and planner both run outside the voice loop in tests."""
    _reset()
    assert trace.make_record(heard="h", lane="l", route_reason="r", model="m",
                             tool_calls=[], spoken_reply="s")["turn_id"] is None
    assert dlog.make_record("raw", "skill")["turn_id"] is None
    print("ok  sinks degrade to turn_id=None outside a turn")


# --- (d) normalization is a real stage --------------------------------------

def test_normalize_is_identity_in_phase_0():
    for text in ("haze jarvis open valorant", "Hey Jarvis, do the thing", "hello"):
        out, rules, report = normalize.normalize(text)
        assert out == text, "Phase 0 must not change the text"
        assert rules == [], "no rules applied yet — Phase 1 fills this"
        assert "variants" in report
    print("ok  (d) normalization is a real stage and an exact identity")


def test_wake_stripper_disagreement_is_visible():
    """The whole point of (d): the four strippers disagree and it must show."""
    rep = normalize.wake_report("haze jarvis open valorant")
    variants = rep["variants"]
    assert not rep["agree"], "'haze jarvis' must register as a disagreement"
    assert variants["agent._WAKE_PREFIX"]["changed"] is True, \
        "agent._WAKE_PREFIX is the only one that strips 'haze'"
    assert variants["loop._WAKE_RE"]["changed"] is False
    assert variants["log._WAKE_STRIP"]["changed"] is False
    # and an utterance every stripper handles the same way must read as agreeing
    assert normalize.wake_report("Hey Jarvis, open valorant")["agree"] is True
    assert "DISAGREE" in normalize.because(rep)
    print("ok  (d) the 'haze jarvis' divergence is visible per turn")


def test_confirm_excluded_from_agreement():
    """confirm.resolve strips nothing BY DESIGN; counting it would make `agree`
    false for every wake-prefixed utterance and drown the real signal."""
    rep = normalize.wake_report("Hey Jarvis, open valorant")
    assert rep["variants"]["confirm.resolve"]["in_agreement"] is False
    assert rep["agree"] is True
    print("ok  (d) confirm.resolve is reported but excluded from the agreement")


# --- per-step execution: latency, honesty, payload --------------------------

def test_step_records_latency_and_honesty_verdict():
    _reset()
    registry.register("_dt_ok", lambda: "did it")
    registry.register("_dt_unsure", lambda: "Did it but couldn't confirm it saved")
    registry.register(
        "_dt_bad", lambda: (_ for _ in ()).throw(registry.ToolError("nope")))
    dtrace.begin()
    honesty.run_tool_honestly("_dt_ok")
    honesty.run_tool_honestly("_dt_unsure")
    honesty.run_tool_honestly("_dt_bad")
    row = dtrace.finish()
    steps = row["steps"]
    assert [s["tool"] for s in steps] == ["_dt_ok", "_dt_unsure", "_dt_bad"]
    assert all(isinstance(s["ms"], int) for s in steps), "every step must be timed"
    assert steps[0]["honesty_verdict"] == honesty.SUCCESS
    assert steps[1]["honesty_verdict"] == honesty.UNCONFIRMED
    assert steps[1]["honesty_marker"] == "couldn't confirm", \
        "WHICH marker matched must be recorded, or the verdict is unfalsifiable"
    assert steps[2]["honesty_verdict"] == honesty.FAILURE
    assert steps[2]["ok"] is False
    print("ok  per-step latency + honesty verdict + the marker that fired")


def test_payload_sidecar_is_untruncated():
    """A 25-element screen_locate payload must survive whole; the inline result
    stays capped. This is what makes grade_v5.py's element_id check runnable
    against production turns."""
    _reset()
    big = {"elements": [{"id": f"el_{i}", "label": f"B{i}",
                         "bbox": [i, i, i + 9, i + 9], "conf": 0.9}
                        for i in range(1, 26)],
           "window": "Music Player", "resolution": [2560, 1440]}
    registry.register("screen_locate", lambda q: json.dumps(big))
    tid = dtrace.begin()
    registry.run("screen_locate", "every button")
    row = dtrace.finish()
    step = row["steps"][-1]
    assert step["result_sha256"], "a structured tool must get a sidecar"
    assert len(step["result"]) <= 600, "the inline result stays capped"
    files = list(dtrace.payload_dir(tid).glob("*.json"))
    assert files, "sidecar file must exist"
    restored = json.loads(json.loads(files[0].read_text(encoding="utf-8")))
    assert len(restored["elements"]) == 25, "all 25 elements must survive"
    print("ok  payload sidecar keeps all 25 elements (inline result stays capped)")


def test_non_payload_tool_gets_no_sidecar():
    _reset()
    registry.register("_dt_plain", lambda: "short answer")
    tid = dtrace.begin()
    registry.run("_dt_plain")
    row = dtrace.finish()
    assert row["steps"][-1].get("result_sha256") is None
    assert not dtrace.payload_dir(tid).exists(), "no sidecar dir for plain tools"
    print("ok  non-structured tools cost no sidecar")


def test_confirm_gate_links_across_turns():
    _reset()
    t1 = dtrace.begin()
    registry.register("_dt_risky",
                      lambda: confirm.stage("Clicking Submit", lambda: "CLICKED"))
    registry.run("_dt_risky")
    row1 = dtrace.finish()
    assert row1["confirm"]["state"] == "staged"

    t2 = dtrace.begin()
    assert confirm.resolve("yes go ahead") == "CLICKED"
    row2 = dtrace.finish()
    assert row2["confirm"]["state"] == "resolved"
    assert row2["confirm"]["ref_turn_id"] == t1, \
        "the resolving turn must point back at the staging turn"
    assert t2 != t1
    print("ok  the confirm gate links resolution back to the staging turn")


def test_config_fingerprint_and_warnings():
    _reset()
    dtrace.begin()
    row = dtrace.finish()
    cfg = row["config"]
    for key in ("brain_model", "vision_model", "tts_backend", "persona",
                "flags", "warnings"):
        assert key in cfg, key
    assert "JARVIS_PLANNER" in cfg["flags"]
    assert isinstance(cfg["warnings"], list)
    print("ok  config fingerprint records model placement, flags and warnings")


def test_env_duplicate_detector_finds_a_real_duplicate():
    """The detector must actually work — .env currently has no duplicates (the
    OLLAMA_MODEL one was fixed), so prove it against a synthetic file. Key NAMES
    only, never values (rule #3)."""
    d = Path(tempfile.mkdtemp(prefix="dupenv_"))
    env = d / ".env"
    env.write_text("A=1\nOLLAMA_MODEL=secret_one\n# C=3\n"
                   "OLLAMA_MODEL=secret_two\nB=2\n  INDENTED=4\n",
                   encoding="utf-8")
    dupes = dtrace._env_duplicate_keys(env)          # the REAL function
    assert dupes == ["OLLAMA_MODEL"], dupes
    assert all("secret" not in x for x in dupes), "must never leak a value"
    # a clean file reports nothing, and a missing file is not an error
    clean = d / "clean.env"
    clean.write_text("A=1\nB=2\n", encoding="utf-8")
    assert dtrace._env_duplicate_keys(clean) == []
    assert dtrace._env_duplicate_keys(d / "nope.env") == []
    print("ok  duplicate-key detection works, and reports names only")


def test_route_reason_names_the_matcher_not_the_lane():
    """(a) The field named route_reason must carry the rule that fired.

    Imports voice.loop with RealtimeSTT stubbed so no audio stack is needed.
    """
    _reset()
    import types
    sys.modules.setdefault("RealtimeSTT",
                           types.SimpleNamespace(AudioToTextRecorder=object))
    from voice import loop

    dtrace.begin()
    reason = loop._record_route("desktop", {
        "desktop_req": ("app_open", "valorant"),
        "is_tab_close": False, "search_query": None,
        "note_req": None, "brain_lane": None})
    row = dtrace.finish(lane="desktop")
    assert reason != "desktop", "the reason must not just be the lane label"
    assert "_desktop_intent" in reason
    assert row["route"]["matcher"] == "_desktop_intent"
    assert row["route"]["considered"] == ["_desktop_intent"]

    # a turn where several matchers fired records the losers too
    dtrace.begin()
    reason2 = loop._record_route("screen", {
        "screen_ctl": ("screen_click", "play"),
        "desktop_req": ("app_open", "spotify"), "brain_lane": None})
    row2 = dtrace.finish(lane="screen")
    assert row2["route"]["matcher"] == "_screen_control_intent"
    assert "_desktop_intent" in row2["route"]["considered"]
    assert "also fired" in reason2

    # and the agent fallthrough is itself recorded as the decision
    dtrace.begin()
    reason3 = loop._record_route("agent", {"brain_lane": "agent",
                                           "desktop_req": None})
    row3 = dtrace.finish(lane="agent")
    assert row3["route"]["matcher"] == "fallthrough:agent"
    assert "no keyword matcher fired" in reason3
    print("ok  (a) route_reason names the matcher that fired, plus the losers")


def test_smartlane_route_reason_reaches_the_trace():
    """(a), continued: the smart-lane decision has five distinct reasons and the
    one that fired must be identifiable."""
    _reset()
    from brain import agent
    # Pin the flag explicitly. agent._SMART_LANE is bound at IMPORT time from
    # the environment, and an earlier test that imports voice.loop pulls in
    # agents.config -> load_dotenv(), so the ambient value depends on test
    # ORDER. Asserting against a pinned value keeps this deterministic.
    original = agent._SMART_LANE
    try:
        agent._SMART_LANE = "grok"                  # lane enabled

        dtrace.begin()
        agent._wants_smart_lane("open valorant")    # action word -> stays local
        row = dtrace.finish()
        assert row["route"]["smart_lane"] is False
        assert "action word" in row["route"]["smart_lane_because"]

        dtrace.begin()
        agent._wants_smart_lane("what is the meaning of it all")  # no search intent
        row2 = dtrace.finish()
        assert "search intent" in row2["route"]["smart_lane_because"]

        dtrace.begin()
        agent._wants_smart_lane("please search the web for a long enough "
                                "question to clear the word threshold")
        row3 = dtrace.finish()
        assert row3["route"]["smart_lane_because"], "a reason is always recorded"

        # the flag-off branch is a DIFFERENT reason from all of the above
        agent._SMART_LANE = "off"
        dtrace.begin()
        agent._wants_smart_lane("search the web for anything at all")
        row4 = dtrace.finish()
        assert "off" in row4["route"]["smart_lane_because"]
        assert "action word" not in row4["route"]["smart_lane_because"]
    finally:
        agent._SMART_LANE = original
    print("ok  (a) the smart-lane reason that fired is identifiable")


def test_tools_offered_names_and_count():
    """(b) NAMES and count, and the gate-open case must differ from gate-closed —
    that is the distinction between 'the gate was shut' and 'the model declined'."""
    _reset()
    from tools import bootstrap
    bootstrap.register_all()
    from brain import agent

    closed = agent._schemas(False)
    opened = agent._schemas(True)
    names_closed = [s["function"]["name"] for s in closed]
    names_open = [s["function"]["name"] for s in opened]
    assert len(opened) == len(closed) + 3
    for gated in ("web_search", "ask_grok", "ask_gemini"):
        assert gated not in names_closed, f"{gated} must be withheld (rule #6)"
        assert gated in names_open

    # the hook records both, via the same path respond() uses
    dtrace.begin()
    agent._dt("prompt", tools_offered=names_closed,
              tools_offered_count=len(names_closed), search_tools_offered=False,
              because="no _SEARCH_INTENT match")
    row = dtrace.finish()
    p = row["prompt"]
    assert p["tools_offered_count"] == len(names_closed)
    assert isinstance(p["tools_offered"], list) and p["tools_offered"], \
        "names, not just a count"
    assert p["search_tools_offered"] is False
    print(f"ok  (b) tools_offered logs names + count "
          f"({len(closed)} closed / {len(opened)} open)")


def test_contextvar_isolation_from_threads():
    """A background thread must not see or pollute the turn's row."""
    _reset()
    import threading
    dtrace.begin()
    seen = {}

    def bg():
        seen["tid"] = dtrace.turn_id()
        dtrace.add_step(tool="from_thread")

    t = threading.Thread(target=bg)
    t.start()
    t.join()
    row = dtrace.finish()
    assert seen["tid"] is None, "a fresh thread must not inherit the turn"
    assert not any(s.get("tool") == "from_thread" for s in row["steps"])
    print("ok  contextvar scoping keeps background threads out of the row")


_TESTS = [
    test_noop_outside_a_turn,
    test_begin_finish_writes_one_row,
    test_unrun_stages_are_null_not_missing,
    test_turn_id_is_filesystem_safe,
    test_bad_values_do_not_break_a_row,
    test_long_strings_are_capped,
    test_step_cap,
    test_turn_id_joins_all_four_sinks,
    test_sinks_carry_null_turn_id_outside_a_turn,
    test_normalize_is_identity_in_phase_0,
    test_wake_stripper_disagreement_is_visible,
    test_confirm_excluded_from_agreement,
    test_step_records_latency_and_honesty_verdict,
    test_payload_sidecar_is_untruncated,
    test_non_payload_tool_gets_no_sidecar,
    test_confirm_gate_links_across_turns,
    test_config_fingerprint_and_warnings,
    test_env_duplicate_detector_finds_a_real_duplicate,
    test_route_reason_names_the_matcher_not_the_lane,
    test_smartlane_route_reason_reaches_the_trace,
    test_tools_offered_names_and_count,
    test_contextvar_isolation_from_threads,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} DTRACE TESTS PASSED")
