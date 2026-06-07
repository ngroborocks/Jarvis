"""
Config for the Phase 3B/3C tools (browser, OBS, app launch, web search).

Reads tunables from .env at runtime (same pattern as agents/config.py). Every
external-tool knob lives here so the tool modules stay clean and swappable.
"""

import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _get(name: str, default: str) -> str:
    return os.getenv(name, default)


# --- OBS (obs-websocket) ---
OBS_HOST = _get("OBS_HOST", "localhost")
OBS_PORT = int(_get("OBS_PORT", "4455"))            # obs-websocket v5 default port
OBS_PASSWORD = _get("OBS_PASSWORD", "")             # set in OBS > Tools > WebSocket
OBS_GAME_SCENE = _get("OBS_GAME_SCENE", "Game")     # scene to switch to when streaming

# --- Browser (Playwright) ---
# Persisted profile dir so logins (e.g. Twitch) survive between launches. Kept
# OUTSIDE the Jarvis project folder (rule #8).
BROWSER_PROFILE_DIR = _get(
    "BROWSER_PROFILE_DIR",
    os.path.join(os.path.expanduser("~"), "jarvis_browser_profile"),
)
BROWSER_HEADLESS = _get("BROWSER_HEADLESS", "false").strip().lower() == "true"
TWITCH_CHAT_URL = _get("TWITCH_CHAT_URL", "https://www.twitch.tv/popout/CHANNEL/chat")

# --- App launch ---
# Full command line to launch Valorant via the Riot Client. Adjust the path to
# match the install. Launch ONLY — Jarvis never sends input INTO the game (rule #2).
VALORANT_LAUNCH = _get(
    "VALORANT_LAUNCH",
    r"C:\Riot Games\Riot Client\RiotClientServices.exe "
    r"--launch-product=valorant --launch-patchline=live",
)

# --- Web search (GATED — rule #6) ---
WEBSEARCH_MAX_RESULTS = int(_get("WEBSEARCH_MAX_RESULTS", "5"))

# When true, a *complex* query (see tools/search_router.py) is routed to the AI
# search provider below instead of DuckDuckGo's instant-answer API. Simple,
# single-fact queries still use DuckDuckGo (fast + free).
AI_SEARCH_AUTO = _get("AI_SEARCH_AUTO", "true").strip().lower() == "true"

# Which web-grounded AI answers complex searches: "gemini" | "grok".
AI_SEARCH_PROVIDER = _get("AI_SEARCH_PROVIDER", "gemini").strip().lower()

# Gemini (Google AI Studio) — REST, no SDK needed. Key: https://aistudio.google.com
GEMINI_API_KEY = _get("GEMINI_API_KEY", "")
GEMINI_MODEL = _get("GEMINI_MODEL", "gemini-2.0-flash")

# Grok (xAI) — OpenAI-compatible REST. Key: https://console.x.ai
GROK_API_KEY = _get("GROK_API_KEY", _get("XAI_API_KEY", ""))
GROK_MODEL = _get("GROK_MODEL", "grok-3")
