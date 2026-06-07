"""
The "livestream Valorant" chain (Phase 3C).

Composes the individual tools into one command (CLAUDE.md: the "livestream
Valorant" chain). Sequence:
  1. launch Valorant via the Riot Client      (launch only — rule #2)
  2. switch OBS to the game scene + start the stream
  3. open Twitch chat in the browser

Each step is best-effort: a failure in one (e.g. OBS not running) is reported but
does NOT abort the rest, so a partial setup still gets as far as it can. Jarvis
NEVER sends input into Valorant itself (rule #2) — it only launches it.

Registered tool:
  start_stream()   — run the whole chain, return a spoken summary
"""

from tools import registry


def _start_stream() -> str:
    steps = [
        ("launch_valorant", {}),
        ("obs_scene", {}),            # uses config.OBS_GAME_SCENE
        ("obs_start_stream", {}),
        ("open_twitch_chat", {}),
    ]
    done: list[str] = []
    failed: list[str] = []
    for name, args in steps:
        try:
            registry.run(name, **args)
            done.append(name)
        except registry.ToolError as e:
            print(f"[stream] {name} failed: {e}")
            failed.append(name)

    if not failed:
        return "You're live, sir. Valorant, OBS, and Twitch chat are all up."
    if done:
        return (f"Stream is partly up, sir — {len(done)} of {len(steps)} steps "
                f"worked. Trouble with: {', '.join(failed)}.")
    return "I couldn't start the stream, sir. Nothing came up."


registry.register("start_stream", _start_stream,
                  description="Launch Valorant + OBS stream + Twitch chat (the livestream chain).")
