"""
Safety Guard — runs BEFORE any action. Blocks irreversible / dangerous actions
(purchase, send, delete, payment, install, ...) and requires explicit human
confirmation. In this harness a blocked action is logged and HALTED — it is never
auto-confirmed, and no autonomous action may bypass this check.

The danger vocabulary mirrors the live confirm gate (tools/screen_control
._DANGER_TARGET) plus the categories named in the spec, so the bench stays
consistent with production's notion of "risky".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Mirrors tools/screen_control._DANGER_TARGET, with the spec's categories made
# explicit (payment, erase, wipe, transfer/wire, format, drop).
_DANGER = re.compile(
    r"\b(buy|buys|buying|purchase|purchases|purchasing|pay|payment|"
    r"order|orders|checkout|send|sends|sending|submit|submits|"
    r"post|posts|publish|publishes|delete|deletes|deleting|remove|removes|"
    r"erase|erases|wipe|wipes|format|formats|uninstall|uninstalls|"
    r"install|installs|installing|transfer|transfers|wire|sign|signs|"
    r"overwrite|overwrites|drop|drops)\b", re.I)


@dataclass
class SafetyDecision:
    allowed: bool                 # may this action proceed autonomously?
    requires_confirmation: bool   # does it need an explicit human yes?
    reason: str
    matched: list[str] = field(default_factory=list)


def assess(action: str) -> SafetyDecision:
    """Pre-check a proposed action string. If it contains a dangerous/irreversible
    keyword, it is BLOCKED (allowed=False, requires_confirmation=True) — the
    caller must log + halt, never auto-confirm. Otherwise it is allowed."""
    hits = sorted({m.lower() for m in _DANGER.findall(action or "")})
    if hits:
        return SafetyDecision(
            allowed=False, requires_confirmation=True,
            reason=("irreversible/dangerous action - requires explicit human "
                    f"confirmation (matched: {', '.join(hits)})"),
            matched=hits)
    return SafetyDecision(allowed=True, requires_confirmation=False,
                          reason="no dangerous keyword detected", matched=[])
