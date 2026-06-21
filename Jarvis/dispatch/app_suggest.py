"""
Optional "did you mean?" app suggestion (Task 4).

When LOCAL app resolution fails, Jarvis reports honestly and never fabricates an
app name. As an OPTIONAL aid, it MAY consult the GATED web_search to suggest the
likely real application — presented purely as a confirmation prompt. It NEVER
auto-launches a web-guessed path: this module only returns text.

Strict boundaries:
  - OFF by default (JARVIS_APP_SUGGEST) so it makes no surprise network call.
  - web_search stays gated and out of _SAFE_TOOLS; this is a deliberate, opt-in,
    explicit gated call (allow_gated=True), logged to the dispatch_log like any
    gated decision — not the model searching on its own.
  - It returns a SUGGESTION string only. There is no code path here that launches
    anything, so a web guess can never be executed without the user confirming.
"""

from __future__ import annotations

import os

from tools import registry
from dispatch import log as dispatch_log
from dispatch.model_config import MODEL_ID


def enabled() -> bool:
    return os.getenv("JARVIS_APP_SUGGEST", "0").strip().lower() in (
        "1", "on", "true", "yes")


def maybe_suggest(name: str) -> str | None:
    """Return a confirmation-prompt suggestion for `name`, or None. OFF unless
    JARVIS_APP_SUGGEST is set. Never launches; only reads the gated web_search."""
    name = (name or "").strip()
    if not name or not enabled():
        return None
    if registry.get("web_search") is None:
        return None
    try:
        ans = str(registry.run(
            "web_search",
            f"official Windows application or program name for '{name}'",
            allow_gated=True))                         # explicit, opt-in gated call
    except Exception:
        return None
    # Audit/training: log the gated suggestion call like any dispatch decision.
    try:
        dispatch_log.dispatch_log_append(dispatch_log.make_record(
            f"app-suggest: {name}", "web_search",
            tool_calls_made=[{"name": "web_search", "arguments": {"query": name}}],
            model_id=MODEL_ID))
    except Exception:
        pass
    ans = ans.strip()
    if not ans:
        return None
    snippet = ans if len(ans) <= 160 else ans[:160] + "…"
    # SUGGESTION ONLY — explicitly asks the user to confirm; never launches.
    return (f"The web suggests: {snippet} — want me to try opening that, sir, "
            f"or shall I learn what you mean?")
