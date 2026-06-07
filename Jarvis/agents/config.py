"""
Config for agent dispatch (Phase 2).

Reads secrets + tunables from .env at runtime (CLAUDE.md hard rule #3 — never
commit secrets; .env is gitignored). Every Claude-dispatch knob lives here so the
dispatcher stays clean and everything tunable is in one place.

python-dotenv is optional: if it isn't installed yet (e.g. during Phase 0/1
hardware testing) we fall back to the real process environment, so importing this
module never breaks the voice stack.
"""

import os

try:
    from dotenv import load_dotenv
    load_dotenv()                      # reads .env from CWD / nearest parent
except ImportError:
    pass                               # rely on real environment variables


def _get(name: str, default: str) -> str:
    return os.getenv(name, default)


# --- Anthropic / Claude Code CLI ---
ANTHROPIC_API_KEY = _get("ANTHROPIC_API_KEY", "")

# How the dispatched `claude` CLI authenticates:
#   "subscription" — rely on the CLI's own signed-in session (your Claude plan).
#                    No ANTHROPIC_API_KEY needed; jobs run on your subscription.
#   "api_key"      — require ANTHROPIC_API_KEY (separate pay-per-token billing).
# Default to subscription so we don't demand a second, separately-billed account.
CLAUDE_AUTH_MODE = _get("CLAUDE_AUTH_MODE", "subscription").strip().lower()

# Path to the Claude Code CLI. [FLAG] `claude` was NOT on PATH during the Phase 2
# build — set CLAUDE_BIN in .env to the full path (e.g. ...\npm\claude.cmd) if the
# bare name doesn't resolve on hardware.
CLAUDE_BIN = _get("CLAUDE_BIN", "claude")

CLAUDE_MODEL = _get("CLAUDE_MODEL", "claude-sonnet-4-6")

# Permission mode for headless runs. No human is at the keyboard to approve, so a
# non-interactive mode is required: acceptEdits | bypassPermissions | plan | default.
# Default acceptEdits lets the job edit files but still blocks the riskier actions;
# use bypassPermissions only for jobs you fully trust.
CLAUDE_PERMISSION_MODE = _get("CLAUDE_PERMISSION_MODE", "acceptEdits")

# Hard per-job turn cap — a coarse cost bound even before the dollar ledger.
CLAUDE_MAX_TURNS = int(_get("CLAUDE_MAX_TURNS", "30"))

# Where dispatched jobs run (Claude edits files here). MUST be outside the Jarvis
# project folder (CLAUDE.md rule #8) — a job with acceptEdits running inside the
# repo could rewrite Jarvis's own source. Default to a dedicated sandbox under the
# user profile, NOT os.getcwd() (which would usually be the Jarvis repo). Override
# in .env; dispatch refuses if this ever points inside the protected folder.
CLAUDE_WORKDIR = _get(
    "CLAUDE_WORKDIR",
    os.path.join(os.path.expanduser("~"), "jarvis_jobs"),
)

# Wall-clock safety timeout for a single job (seconds).
CLAUDE_TIMEOUT_S = int(_get("CLAUDE_TIMEOUT_S", str(30 * 60)))

# --- Budget cap (runaway-job brake) ---
BUDGET_USD = float(_get("JARVIS_BUDGET_USD", "5.00"))

# --- Phone notifications (optional) ---
NTFY_TOPIC = _get("NTFY_TOPIC", "")               # ntfy.sh topic; empty = disabled
NTFY_SERVER = _get("NTFY_SERVER", "https://ntfy.sh")
