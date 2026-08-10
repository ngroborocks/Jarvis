"""
Post-STT normalization — the stage that did not exist.

Before this module the raw string from `recorder.text()` went straight into the
turn, and every downstream matcher compensated for that individually. Four
different wake-prefix regexes grew up in four different modules and they DO NOT
AGREE — `brain/agent.py` even had to allow "haze" as a mis-hear of "hey", while
`tools/confirm.py` strips nothing at all and takes the raw utterance. There was
no single place where wake-stripping, homophone repair, number/unit
normalization or app-name snapping could happen, and no record of what any of
them changed.

PHASE 0 SCOPE: this is deliberately an IDENTITY transform. `normalize()` returns
the text unchanged and an empty rule list. What it adds is VISIBILITY — it
reports what each of the four existing wake-strippers WOULD do to this
utterance, and whether they disagree, so the disagreement shows up in the
decision trace instead of being folded into four separate silent behaviours.

Consolidating them into one real transform (plus manifest-backed app/contact
snapping and number normalization) is Phase 1 of V6_PLAN.md. Doing it here would
change routing behaviour, which this phase explicitly does not.

NO DUPLICATED PATTERNS. The four strippers are read from the modules that own
them via a lazy import, never copied — a copy would drift from the original the
first time one of them is edited, and reporting a stale pattern would be worse
than reporting nothing. A stripper whose module is not importable yet is
reported as unavailable rather than guessed at.
"""

from __future__ import annotations

import importlib

# (label, module, attribute) for each wake-prefix stripper in the codebase.
# voice.loop is imported LAZILY because it imports this module — a top-level
# import here would be circular. By the time a turn runs, voice.loop is fully
# loaded and its attribute is available.
_WAKE_SOURCES = (
    ("loop._WAKE_RE", "voice.loop", "_WAKE_RE"),
    ("agent._WAKE_PREFIX", "brain.agent", "_WAKE_PREFIX"),
    ("log._WAKE_STRIP", "dispatch.log", "_WAKE_STRIP"),
)

# tools/confirm.py deliberately does no wake-stripping at all: resolve() matches
# yes/no as whole words ANYWHERE in the utterance, so a wake-prefixed
# "Hey Jarvis, yes" still resolves. Recorded explicitly so the trace shows a
# considered choice rather than an omission.
_NO_STRIP = ("confirm.resolve", "matches yes/no anywhere; no prefix strip needed")


def _stripper(module: str, attr: str):
    try:
        return getattr(importlib.import_module(module), attr)
    except Exception:
        return None


def wake_report(text: str) -> dict:
    """What each wake-stripper WOULD produce for `text`, and whether they agree.

    Returns {"variants": {label: {"stripped"|"unavailable", "changed"}},
             "agree": bool, "distinct": int}
    """
    variants: dict[str, dict] = {}
    outcomes: set[str] = set()
    raw = (text or "").strip()
    for label, module, attr in _WAKE_SOURCES:
        rx = _stripper(module, attr)
        if rx is None:
            variants[label] = {"unavailable": True}
            continue
        try:
            out = rx.sub("", raw)
        except Exception:
            variants[label] = {"unavailable": True}
            continue
        variants[label] = {"stripped": out, "changed": out != raw}
        outcomes.add(out)
    # confirm.resolve is reported for completeness but deliberately EXCLUDED from
    # the agreement calculation: it strips nothing BY DESIGN, so counting it
    # would make `agree` False for every wake-prefixed utterance and drown the
    # real signal (e.g. "haze jarvis ...", which only agent._WAKE_PREFIX strips).
    variants[_NO_STRIP[0]] = {"stripped": raw, "changed": False,
                              "note": _NO_STRIP[1], "in_agreement": False}
    return {"variants": variants, "agree": len(outcomes) <= 1,
            "distinct": len(outcomes)}


def normalize(text: str) -> tuple[str, list[str], dict]:
    """Identity in Phase 0. Returns (text, rules_applied, report).

    `rules_applied` is always empty here and is the field Phase 1 fills once the
    four strippers are consolidated and app/contact snapping lands. Callers
    should already be written against it so that change needs no new plumbing.
    """
    report = wake_report(text)
    return text, [], report


def because(report: dict) -> str:
    """One short sentence for the trace's `because` line."""
    if not report:
        return "no normalization report"
    if report.get("agree"):
        return ("identity (Phase 0); all wake-strippers agree on this utterance")
    changed = [k for k, v in (report.get("variants") or {}).items()
               if v.get("changed")]
    return (f"identity (Phase 0); wake-strippers DISAGREE — "
            f"{report.get('distinct')} distinct results, "
            f"stripped by: {', '.join(changed) or 'none'}")
