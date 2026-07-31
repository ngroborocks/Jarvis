"""Skill research — learn-from-the-web loop (feature flag JARVIS_SKILLRESEARCH).

When Jarvis has no way to do something (no direct tool match, skill-cache miss,
actionable request), this package RESEARCHES the web (gated search), PLANS via
the smart lane constrained to the REAL safe-tool schema, EXECUTES through the
normal agent dispatch + honesty chokepoint, and on VERIFIED success records the
plan into the skill cache (tagged source="research") for next time.

Public surface (the only thing brain/agent.py touches): skillresearch.hook.
"""
