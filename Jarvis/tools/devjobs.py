"""
Developer-job tools (Development batch).

Two capabilities, both REUSING what already exists — no duplicate logic:

- `code_dispatch(prompt)` — the HYBRID design's heavy lane: hand a coding/agent
  task to the headless Claude job pipeline (`agents/dispatch.py`). It is the
  single backing tool for every "have Claude do real code work" skill
  (coding-general, debugging, code-review, testing, devops, api-integration,
  database, tech-docs). GATED (external account/spend) and NOT in
  brain/agent._SAFE_TOOLS, so the local model can't spend the Claude budget on
  its own — it runs only via the explicit "Claude, …" voice trigger.

- `regex_test(spec)` — a LOCAL, offline regex sandbox (stdlib `re` only): test a
  pattern against sample text, see what it matches. No network, no spend, safe
  in _SAFE_TOOLS.

Every failure mode returns an explicit spoken line — never a bare empty string
and never an uncaught traceback.
"""

import re

from tools import registry


# --- heavy lane: dispatch a Claude coding job --------------------------------
def code_dispatch(prompt: str) -> str:
    """Fire a headless Claude coding job (fire-and-forget) and ack immediately.

    Reuses agents.dispatch.dispatch, which already enforces the budget cap, the
    rule-#8 workdir guard, and writes the finished job back to vault/outputs.
    The dispatch call itself returns a spoken ack (or a spoken refusal when the
    budget/key/workdir checks fail); we surface that verbatim.
    """
    if not (prompt or "").strip():
        return "What would you like me to have Claude work on, sir?"
    try:
        from agents import dispatch
    except Exception as e:                       # import-time failure -> spoken
        raise registry.ToolError(f"the dispatch pipeline is unavailable: {e}") from e
    try:
        # on_done is a no-op: the result is written back to the vault by the
        # dispatch pipeline, and the live voice path supplies its own notifier.
        return dispatch.dispatch(prompt.strip(), lambda result: None)
    except Exception as e:
        raise registry.ToolError(f"I couldn't start that job, sir: {e}") from e


# --- local lane: offline regex sandbox ---------------------------------------
# Accept a few human separators between the pattern and the test text.
_SEPARATORS = ("|||", " /// ", " :: ", "  ")


def _split_spec(spec: str) -> tuple[str, str]:
    for sep in _SEPARATORS:
        if sep in spec:
            pat, _, text = spec.partition(sep)
            return pat.strip(), text.strip()
    return spec.strip(), ""


def regex_test(spec: str) -> str:
    """Test a regex against sample text. Spec: 'PATTERN ||| TEXT' (or /// , ::).

    Offline, stdlib only. Returns a spoken description of the matches, or an
    explicit failure for an empty/invalid pattern — no exceptions escape.
    """
    if not (spec or "").strip():
        return ("Give me a pattern and some text, sir — like "
                "'\\d+ ||| order 42'.")
    pattern, text = _split_spec(spec)
    if not pattern:
        return "I didn't catch a pattern, sir."
    try:
        rx = re.compile(pattern)
    except re.error as e:
        return f"That isn't a valid pattern, sir: {e}."
    if not text:
        return (f"The pattern {pattern!r} compiles cleanly, sir. Give me some "
                "text after a separator to test it against.")
    matches = list(rx.finditer(text))
    if not matches:
        return f"No match, sir — {pattern!r} doesn't match that text."
    first = matches[0]
    groups = first.groups()
    detail = f"matched {first.group(0)!r}"
    if groups:
        detail += " with groups " + ", ".join(repr(g) for g in groups)
    return f"{len(matches)} match(es), sir: first {detail}."


# GATED — external account/spend. Explicit "Claude, …" trigger only.
registry.register("code_dispatch", code_dispatch, gated=True,
                  description="GATED: dispatch a heavy coding/agent task to a "
                              "headless Claude job (budget-capped; explicit "
                              "'Claude, …' trigger only).")
# LOCAL — offline, safe for the local model.
registry.register("regex_test", regex_test,
                  description="Test a regex against sample text offline "
                              "(spec: 'PATTERN ||| TEXT'). Stdlib re only.")
