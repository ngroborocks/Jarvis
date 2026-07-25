"""skillcache — self-learning command cache (feature-flagged JARVIS_SKILLCACHE).

Verified past commands are stored as (normalized utterance, embedding, exact
executed plan). A small embed+match+adapt layer retrieves and adapts a
known-good plan so repeated commands replay instead of re-reasoning.

HONESTY: the cache only ever PROPOSES a plan. Replayed plans still execute
through the normal dispatcher + honesty chokepoint, and only executions the
chokepoint verified as real successes are ever recorded. See SKILLCACHE_REPORT.md.

Nothing here is imported on the hot path unless JARVIS_SKILLCACHE is enabled;
the two hook sites in brain/agent.py guard every import behind that flag.
"""
