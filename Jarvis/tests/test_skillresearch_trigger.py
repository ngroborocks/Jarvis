"""Trigger-gating + budget units for skillresearch (spec: clarify-worthy never
triggers; questions/chat never trigger; direct tool matches never trigger; the
per-day cap is enforced and fail-safe).

Run: python -m tests.test_skillresearch_trigger
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO))

from skillresearch import budget, config, hook, research  # noqa: E402


def _skip(utterance: str) -> str | None:
    return hook._skip_reason(research.clean(utterance))


def test_actionable_novel_request_may_trigger():
    # Novel actionable tasks with no covered vocabulary -> no skip reason.
    for u in ("compress my vacation photos into an archive",
              "hey jarvis, please convert this presentation to a pdf",
              "eject the usb drive"):
        assert _skip(u) is None, f"{u!r} should be trigger-eligible, got {_skip(u)}"
    print("ok actionable_novel_request_may_trigger")


def test_clarify_worthy_never_triggers():
    for u in ("sort that thing out from earlier",
              "handle it",
              "jarvis, deal with that",
              "you know what to do with the stuff"):
        assert _skip(u) is not None, f"clarify-worthy {u!r} must NOT trigger"
    print("ok clarify_worthy_never_triggers")


def test_questions_and_chat_never_trigger():
    for u in ("what is the tallest building in dubai",
              "how does a jet engine work",
              "is python faster than javascript",
              "hm"):
        assert _skip(u) is not None, f"non-action {u!r} must NOT trigger"
    print("ok questions_and_chat_never_trigger")


def test_direct_tool_match_never_triggers():
    # The local lane already covers these — research must not spend on them.
    for u in ("open obs and start recording",
              "minimize the browser window",
              "add a note that the demo went well",
              "find my budget file"):
        assert _skip(u) == "direct_tool_match", f"{u!r} is covered locally"
    print("ok direct_tool_match_never_triggers")


def _patched_vault(tmp: str):
    """Point the budget file into tmp; return restore()."""
    from memory import vault
    saved = vault.VAULT_DIR
    vault.VAULT_DIR = Path(tmp)
    return lambda: setattr(vault, "VAULT_DIR", saved)


def test_daily_cap_enforced():
    saved_cap = os.environ.get("JARVIS_SKILLRESEARCH_DAILY_CAP")
    with tempfile.TemporaryDirectory() as tmp:
        restore = _patched_vault(tmp)
        try:
            os.environ["JARVIS_SKILLRESEARCH_DAILY_CAP"] = "2"
            assert budget.try_consume() is True
            assert budget.try_consume() is True
            assert budget.try_consume() is False, "3rd trigger must be refused"
            assert budget.spent_today() == 2
        finally:
            restore()
            if saved_cap is None:
                os.environ.pop("JARVIS_SKILLRESEARCH_DAILY_CAP", None)
            else:
                os.environ["JARVIS_SKILLRESEARCH_DAILY_CAP"] = saved_cap
    print("ok daily_cap_enforced")


def test_corrupt_budget_file_refuses_spend():
    with tempfile.TemporaryDirectory() as tmp:
        restore = _patched_vault(tmp)
        try:
            budget.budget_file().parent.mkdir(parents=True, exist_ok=True)
            budget.budget_file().write_text("{not json", encoding="utf-8")
            assert budget.try_consume() is False, \
                "unreadable bookkeeping must refuse, not allow unmetered spend"
        finally:
            restore()
    print("ok corrupt_budget_file_refuses_spend")


def test_flag_default_off():
    saved = os.environ.pop("JARVIS_SKILLRESEARCH", None)
    try:
        assert config.enabled() is False, "JARVIS_SKILLRESEARCH must default OFF"
        assert hook.attempt("compress my vacation photos") is None
    finally:
        if saved is not None:
            os.environ["JARVIS_SKILLRESEARCH"] = saved
    print("ok flag_default_off")


_TESTS = [test_actionable_novel_request_may_trigger,
          test_clarify_worthy_never_triggers,
          test_questions_and_chat_never_trigger,
          test_direct_tool_match_never_triggers,
          test_daily_cap_enforced,
          test_corrupt_budget_file_refuses_spend,
          test_flag_default_off]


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
