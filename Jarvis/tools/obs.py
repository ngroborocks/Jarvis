"""
OBS control via obs-websocket (Phase 3C).

ISOLATED EXTERNAL SERVICE (CLAUDE.md rule #4). Talks to OBS Studio over the
obs-websocket v5 protocol using the `obsws-python` package. The dependency is
imported lazily inside each call so a missing package (or OBS not running) never
breaks the always-on voice stack — the tool just raises a clear ToolError.

Enable the server in OBS: Tools > WebSocket Server Settings > Enable, then set
OBS_PORT / OBS_PASSWORD in .env to match.  [FLAG — verify on hardware.]

Registered tools:
  obs_start_stream()         obs_stop_stream()
  obs_scene(name=...)        — switch to a named scene
"""

from tools import config, registry


def _client():
    """Build a connected obs-websocket request client (lazy import)."""
    try:
        import obsws_python as obs            # pip install obsws-python
    except ImportError as e:
        raise registry.ToolError(
            "OBS control needs the 'obsws-python' package (pip install obsws-python)."
        ) from e
    try:
        return obs.ReqClient(host=config.OBS_HOST, port=config.OBS_PORT,
                             password=config.OBS_PASSWORD, timeout=5)
    except Exception as e:                    # connection refused / auth / OBS down
        raise registry.ToolError(f"couldn't connect to OBS: {e}") from e


def _start_stream() -> str:
    c = _client()
    try:
        c.start_stream()
    except Exception as e:
        raise registry.ToolError(f"OBS start_stream failed: {e}") from e
    return "OBS stream started"


def _stop_stream() -> str:
    c = _client()
    try:
        c.stop_stream()
    except Exception as e:
        raise registry.ToolError(f"OBS stop_stream failed: {e}") from e
    return "OBS stream stopped"


def _set_scene(name: str = "") -> str:
    scene = name or config.OBS_GAME_SCENE
    c = _client()
    try:
        c.set_current_program_scene(scene)
    except Exception as e:
        raise registry.ToolError(f"OBS set_scene({scene!r}) failed: {e}") from e
    return f"OBS scene set to {scene}"


registry.register("obs_start_stream", _start_stream, description="Start the OBS stream.")
registry.register("obs_stop_stream", _stop_stream, description="Stop the OBS stream.")
registry.register("obs_scene", _set_scene, description="Switch OBS to a named scene.")
