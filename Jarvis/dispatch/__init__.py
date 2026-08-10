"""
dispatch — the loggable smart-lane router (feat/brain-dispatch).

Puts a capable local instruct model on main-brain duty, routes requests through
the existing skill/tool registry, and logs every routing decision as structured
training data. NOTHING in this package edits brain/, llm.py, or killswitch.py:
model selection is config (`model_config.py`); the brain's own `_SAFE_TOOLS`
tuple is read but never mutated (`safe_tools.py` adds the local log tool
additively in this package, not in brain/).
"""
