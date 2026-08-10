"""
Truthfulness wrapper (Task 1).

A thin layer the dispatcher uses so the SPOKEN reply can never claim more than the
tool actually did. The tools themselves are the first line of honesty (they raise
registry.ToolError on failure and return an explicit "couldn't confirm" string for
unverifiable actions); this wrapper turns those into a small Outcome the bridge
speaks verbatim — failures are reported plainly, unverifiable actions as
"couldn't confirm", never a confident false success.

It never passes allow_gated, so it can only ever run ungated tools — it cannot be
used to reach a gated/network/account action.
"""

from __future__ import annotations

from dataclasses import dataclass

from tools import registry

SUCCESS = "success"
FAILURE = "failure"
UNCONFIRMED = "unconfirmed"

# Phrases a tool uses to say "I did it but can't prove it worked".
_UNCONFIRMED_MARKERS = (
    "couldn't confirm", "could not confirm", "couldn't verify",
    "could not verify", "but couldn't", "unconfirmed",
)


@dataclass
class Outcome:
    verdict: str          # SUCCESS | FAILURE | UNCONFIRMED
    message: str          # the honest line to speak

    @property
    def ok(self) -> bool:
        return self.verdict == SUCCESS


def matched_marker(text: str) -> str | None:
    """WHICH unconfirmed-marker substring matched, or None.

    The classification below is substring-based, so an UNCONFIRMED verdict is
    unfalsifiable without knowing which phrase triggered it — a tool that merely
    used the words "couldn't confirm" in passing is indistinguishable from a real
    unconfirmed action. Recorded in the decision trace for exactly that reason.
    """
    low = (text or "").lower()
    for m in _UNCONFIRMED_MARKERS:
        if m in low:
            return m
    return None


def classify(text: str) -> str:
    return UNCONFIRMED if matched_marker(text) is not None else SUCCESS


def run_tool_honestly(tool_name: str, *args, **kwargs) -> Outcome:
    """Run an UNGATED tool and report its real outcome. A ToolError becomes an
    explicit FAILURE (its message), never a silent fallthrough or false success.

    `allow_gated` is intentionally NOT forwarded: this wrapper can never run a
    gated tool (registry.run would raise ToolError, surfaced as a failure)."""
    kwargs.pop("allow_gated", None)
    try:
        result = str(registry.run(tool_name, *args, **kwargs))
    except registry.ToolError as e:
        return _traced(Outcome(FAILURE, str(e)), None)
    return _traced(Outcome(classify(result), result), matched_marker(result))


def _traced(outcome: "Outcome", marker: str | None) -> "Outcome":
    """Annotate the step registry.run just recorded with this gate's verdict (H9).

    The verdict was previously computed, returned to the caller, and never
    written to any sink — only the separately-derived trace `outcome` survived.
    This runs AFTER registry.run, so the step already exists; annotate_step
    targets the most recent one. Fail-soft and returns the outcome unchanged, so
    the gate's behaviour is untouched.
    """
    try:
        from dispatch import dtrace
        dtrace.annotate_step(honesty_verdict=outcome.verdict,
                             honesty_marker=marker)
    except Exception:
        pass
    return outcome
