"""
Dispatcher tests (Task 2). Fully offline: the model call is injected, the vault
is a temp dir. Confirms end-to-end routing produces a well-formed dispatch_log
record, captures confidence + alternatives + tool calls, keeps the safe set
ungated, and never offers/▸reaches a gated tool. Run:
    python -m tests.test_dispatch_router
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory import vault
from tools import registry, bootstrap
from dispatch import router, safe_tools, log as dlog


def _temp_vault():
    vault.set_root(Path(tempfile.mkdtemp(prefix="jarvis_router_")))


def _fake_tool_call(*names):
    return {"message": {"content": "",
                        "tool_calls": [{"function": {"name": n, "arguments": {}}}
                                       for n in names]}}


def test_end_to_end_record_is_well_formed():
    _temp_vault()
    bootstrap.register_all()
    res = router.route("open my browser",
                       chat_fn=lambda m, t: _fake_tool_call("browser_tab"))
    assert res.chosen_skill == "browser_tab"
    # The log now holds exactly one well-formed record matching the schema.
    recs = dlog.read_records()
    assert len(recs) == 1
    rec = recs[0]
    assert tuple(rec.keys()) == dlog.SCHEMA
    assert rec["raw_request"] == "open my browser"
    assert rec["chosen_skill"] == "browser_tab"
    assert rec["model_id"] == router.MODEL_ID
    assert rec["outcome_placeholder"] == dlog.OUTCOME_UNLABELLED
    print("ok  end-to-end route writes one schema-correct dispatch_log record")


def test_confidence_and_alternatives_captured():
    _temp_vault()
    bootstrap.register_all()
    # Two competing tool calls: first chosen, rest recorded as alternatives.
    res = router.route("do something",
                       chat_fn=lambda m, t: _fake_tool_call("window_focus",
                                                            "app_open"))
    assert res.chosen_skill == "window_focus"
    assert res.alternatives_considered == ["app_open"]
    assert isinstance(res.confidence, float) and 0.1 <= res.confidence <= 0.95
    # Plain-chat turn -> confidence placeholder None.
    res2 = router.route("thanks", chat_fn=lambda m, t: {"message": {"content": "anytime, sir"}})
    assert res2.chosen_skill == "chat" and res2.confidence is None
    print("ok  confidence estimated; alternatives captured; chat -> placeholder")


def test_routing_error_still_logs():
    _temp_vault()
    bootstrap.register_all()

    def _boom(messages, tools):
        raise RuntimeError("ollama down")
    res = router.route("anything", chat_fn=_boom)
    assert res.chosen_skill == "chat"
    assert dlog.read_records()[-1]["raw_request"] == "anything"
    print("ok  model failure still records the attempt (never crashes caller)")


def test_safe_set_has_no_gated_tool():
    bootstrap.register_all()
    leaked = safe_tools.verify_no_gated()
    assert leaked == [], f"gated tools leaked into SAFE_TOOLS: {leaked}"
    # The new log tool is in the safe set and ungated.
    assert "dispatch_log_append" in safe_tools.SAFE_TOOLS
    assert registry.get("dispatch_log_append").gated is False
    print("ok  SAFE_TOOLS contains no gated tool; log tool present + ungated")


def test_schemas_never_offer_gated_or_the_logger():
    bootstrap.register_all()
    offered = {s["function"]["name"] for s in router._schemas()}
    # Known gated tools must never appear in the model-facing schema list.
    for gated in ("web_search", "ai_search"):
        assert gated not in offered
    # The deterministic logger isn't offered to the model.
    assert "dispatch_log_append" not in offered
    # And nothing offered is actually a gated registry tool.
    for name in offered:
        t = registry.get(name)
        assert t is None or t.gated is False
    print("ok  schemas exclude gated tools and the deterministic logger")


def test_brain_safe_tools_not_mutated():
    # The dispatcher reads brain._SAFE_TOOLS; it must not have changed it.
    from brain import agent
    assert "dispatch_log_append" not in agent._SAFE_TOOLS, \
        "brain._SAFE_TOOLS must remain untouched (protected file)"
    assert set(agent._SAFE_TOOLS).issubset(set(safe_tools.SAFE_TOOLS))
    print("ok  brain._SAFE_TOOLS untouched; dispatcher set is a superset")


_TESTS = [
    test_end_to_end_record_is_well_formed,
    test_confidence_and_alternatives_captured,
    test_routing_error_still_logs,
    test_safe_set_has_no_gated_tool,
    test_schemas_never_offer_gated_or_the_logger,
    test_brain_safe_tools_not_mutated,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} DISPATCH-ROUTER TESTS PASSED")
