"""
App launcher (Phase 3C).

Launches external programs (e.g. Valorant via the Riot Client). LAUNCH ONLY —
this module starts a process and nothing more. It NEVER sends mouse/keyboard
input into any launched app; for Valorant that would trip Vanguard anti-cheat
(CLAUDE.md hard rule #2). Every command is screened through the Rule #8 guard
before it runs, so a launch can never target the Jarvis project folder.

Registered tools:
  launch_app(command)   — launch an arbitrary command line (guarded)
  launch_valorant()     — launch Valorant via config.VALORANT_LAUNCH
"""

import shlex
import subprocess

from security.paths import check_command_safety
from tools import config, registry


def _launch(command: str) -> str:
    """Launch a command line as a detached process. Returns a status string."""
    if not command or not command.strip():
        raise registry.ToolError("launch: empty command")
    # Rule #8: refuse anything pointing at the protected project folder.
    check_command_safety(command)
    # posix=False keeps Windows backslashes in paths intact.
    argv = shlex.split(command, posix=False)
    try:
        subprocess.Popen(argv, close_fds=True)
    except FileNotFoundError as e:
        raise registry.ToolError(f"launch: not found — {argv[0]!r}") from e
    except OSError as e:
        raise registry.ToolError(f"launch failed: {e}") from e
    return f"Launched {argv[0]}"


def _launch_valorant() -> str:
    # Launch only — never drives the game window (rule #2).
    return _launch(config.VALORANT_LAUNCH)


registry.register("launch_app", _launch,
                  description="Launch an external program by command line (launch only).")
registry.register("launch_valorant", _launch_valorant,
                  description="Launch Valorant via the Riot Client (no input injection).")
