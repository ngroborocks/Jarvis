"""
Safe-tool allowlist for the dispatcher (additive — no protected-file edit).

The existing brain's allowlist is the hardcoded tuple `brain.agent._SAFE_TOOLS`,
which lives in a PROTECTED file (brain/). This branch must not edit it. So we
READ it here (import only, never mutate) and additively append the new local
tools — `dispatch_log_append` and `dispatch_log_flag_last` — to form the
dispatcher's safe set.

This satisfies "dispatch_log append + miss-flag are in the safe set, local,
append-only, never gated" WITHOUT touching brain/. The equivalent change to the
protected tuple is left for sign-off (see the branch report), not made here.

Invariant: every tool in SAFE_TOOLS must be ungated. `verify_no_gated()` is the
runtime guard used by the checks.
"""

from brain import agent as _agent          # read-only: we never assign to it
from dispatch import log as _log            # importing registers dispatch_log_append
from tools import registry

DISPATCH_LOG_TOOL = "dispatch_log_append"
DISPATCH_FLAG_TOOL = "dispatch_log_flag_last"

# brain._SAFE_TOOLS (read, not edited) + the new local append-only log tools.
SAFE_TOOLS: tuple[str, ...] = tuple(_agent._SAFE_TOOLS) + (
    DISPATCH_LOG_TOOL, DISPATCH_FLAG_TOOL)

# Argument names, mirroring the brain's map plus the log tools' args.
ARG_NAME: dict[str, str] = dict(_agent._ARG_NAME)
ARG_NAME[DISPATCH_LOG_TOOL] = "record"
ARG_NAME[DISPATCH_FLAG_TOOL] = "reason"

# The logger + miss-flag are operator/dispatcher-owned, NOT offered to the model
# as callable schemas (prevents the model from spamming log writes); they remain
# members of the safe set per the requirement.
MODEL_FACING_EXCLUDE = frozenset({DISPATCH_LOG_TOOL, DISPATCH_FLAG_TOOL})


def verify_no_gated() -> list[str]:
    """Return the names of any gated tools in SAFE_TOOLS (should be empty).

    A tool that isn't registered yet is treated as not-gated (it can't be run at
    all until its module is imported); the check focuses on gated leakage.
    """
    gated = []
    for name in SAFE_TOOLS:
        tool = registry.get(name)
        if tool is not None and tool.gated:
            gated.append(name)
    return gated
