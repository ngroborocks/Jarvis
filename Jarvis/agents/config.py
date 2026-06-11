"""
Config for agent dispatch (Phase 2).

Reads secrets + tunables from .env at runtime (CLAUDE.md hard rule #3 — never
commit secrets; .env is gitignored). Every Claude-dispatch knob lives here so the
dispatcher stays clean and everything tunable is in one place.

python-dotenv is optional: if it isn't installed yet (e.g. during Phase 0/1
hardware testing) we fall back to the real process environment, so importing this
module never breaks the voice stack.
"""

import glob
import os
import re
import shutil

try:
    from dotenv import load_dotenv
    load_dotenv()                      # reads .env from CWD / nearest parent
except ImportError:
    pass                               # rely on real environment variables


def _get(name: str, default: str) -> str:
    return os.getenv(name, default)


def _discover_vscode_claude() -> str:
    """Find the newest VS Code extension claude.exe.

    The Claude Code VS Code extension ships its own `claude.exe` under a
    version-stamped folder (anthropic.claude-code-X.Y.Z-win32-x64). That version
    bumps on every extension update, so a hardcoded path in .env goes stale and
    silently breaks dispatch (the FLAG in this file). Pick the highest-versioned
    binary that actually exists so dispatch self-heals across updates.
    """
    pattern = os.path.join(
        os.path.expanduser(r"~\.vscode\extensions"),
        "anthropic.claude-code-*", "resources", "native-binary", "claude.exe")

    def _ver(path: str) -> tuple:
        m = re.search(r"claude-code-(\d+)\.(\d+)\.(\d+)", path)
        return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)

    candidates = [p for p in glob.glob(pattern) if os.path.exists(p)]
    return max(candidates, key=_ver) if candidates else ""


def _resolve_claude_bin(configured: str) -> str:
    """Return a usable path to the Claude CLI, self-healing if the configured one
    is stale. Order: an existing explicit path -> `claude` on PATH -> newest VS
    Code extension binary -> the configured value (so dispatch fails with a clear
    'couldn't find claude' message rather than a silent wrong path)."""
    if configured and configured != "claude" and os.path.exists(configured):
        return configured
    on_path = shutil.which(configured) or shutil.which("claude")
    if on_path:
        return on_path
    discovered = _discover_vscode_claude()
    return discovered or configured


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
CLAUDE_BIN = _resolve_claude_bin(_get("CLAUDE_BIN", "claude"))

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
