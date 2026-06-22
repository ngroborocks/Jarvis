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

import re
import shlex
import subprocess

from security.paths import check_command_safety
from tools import config, registry


def _split_command(command: str) -> list[str]:
    r"""Split a launch command into [exe, *args] WITHOUT truncating an exe path
    that contains spaces. Plain shlex splits ``C:\Riot Games\...\X.exe`` at the
    first space (-> argv[0]='C:\Riot', nothing launches); we keep the exe whole by
    honouring quotes or, for an unquoted path, splitting at the first ``.exe``."""
    c = command.strip()
    if c.startswith('"'):                       # quoted exe -> take up to closing "
        end = c.find('"', 1)
        if end != -1:
            rest = c[end + 1:].strip()
            return [c[1:end]] + (shlex.split(rest, posix=False) if rest else [])
    m = re.match(r"(?i)^(?P<exe>.+?\.exe)(?:\s+(?P<args>.*))?$", c)
    if m:                                       # unquoted exe path (may have spaces)
        rest = m.group("args")
        return [m.group("exe")] + (shlex.split(rest, posix=False) if rest else [])
    # No exe path to protect -> ordinary command (posix=False keeps backslashes).
    return shlex.split(c, posix=False)


def _launch(command: str) -> str:
    """Launch a command line as a detached process. Returns a status string."""
    if not command or not command.strip():
        raise registry.ToolError("launch: empty command")
    # Rule #8: refuse anything pointing at the protected project folder.
    check_command_safety(command)
    argv = _split_command(command)
    try:
        subprocess.Popen(argv, close_fds=True)
    except FileNotFoundError as e:
        raise registry.ToolError(f"launch: not found — {argv[0]!r}") from e
    except OSError as e:
        raise registry.ToolError(f"launch failed: {e}") from e
    return f"Launched {argv[0]}"


def _launch_valorant() -> str:
    # Launch only — never drives the game window (rule #2). Fail honestly when the
    # command isn't configured rather than emitting a fake "Launched" on a stub.
    cmd = (config.VALORANT_LAUNCH or "").strip()
    if not cmd:
        raise registry.ToolError(
            "no Valorant launch command configured, sir — set VALORANT_LAUNCH in .env")
    return _launch(cmd)


registry.register("launch_app", _launch,
                  description="Launch an external program by command line (launch only).")
registry.register("launch_valorant", _launch_valorant,
                  description="Launch Valorant via the Riot Client (no input injection).")
