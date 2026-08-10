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


def classify(text: str) -> str:
    low = (text or "").lower()
    return UNCONFIRMED if any(m in low for m in _UNCONFIRMED_MARKERS) else SUCCESS


def run_tool_honestly(tool_name: str, *args, **kwargs) -> Outcome:
    """Run an UNGATED tool and report its real outcome. A ToolError becomes an
    explicit FAILURE (its message), never a silent fallthrough or false success.

    `allow_gated` is intentionally NOT forwarded: this wrapper can never run a
    gated tool (registry.run would raise ToolError, surfaced as a failure)."""
    kwargs.pop("allow_gated", None)
    try:
        result = str(registry.run(tool_name, *args, **kwargs))
    except registry.ToolError as e:
        return Outcome(FAILURE, str(e))
    return Outcome(classify(result), result)
