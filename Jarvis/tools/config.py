"""
Config for the Phase 3B/3C tools (browser, OBS, app launch, web search).

Reads tunables from .env at runtime (same pattern as agents/config.py). Every
external-tool knob lives here so the tool modules stay clean and swappable.
"""

import os
import re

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

# --- Twitch ---
# The real channel is sourced from .env (JARVIS_TWITCH_CHANNEL) and never
# hardcoded. A full-URL override (TWITCH_CHAT_URL) still wins, but a leftover
# ".../CHANNEL/chat" placeholder is treated as UNCONFIGURED. When no channel is
# configured, twitch_chat_url() returns "" so open_twitch_chat fails honestly
# ("no Twitch channel configured, sir") instead of opening a dead placeholder.
TWITCH_CHANNEL = _get("JARVIS_TWITCH_CHANNEL", "").strip()
_TWITCH_CHAT_URL_OVERRIDE = _get("TWITCH_CHAT_URL", "").strip()

# Pull the channel name out of a twitch.tv URL: ".../popout/<channel>/chat" or a
# plain "twitch.tv/<channel>". The literal "CHANNEL" placeholder is ignored.
_TWITCH_CHANNEL_IN_URL = re.compile(r"twitch\.tv/(?:popout/)?([A-Za-z0-9_]{2,})", re.I)


def twitch_channel() -> str:
    """Resolve the Twitch channel NAME from EITHER source: JARVIS_TWITCH_CHANNEL
    (preferred if set) OR parsed out of TWITCH_CHAT_URL. '' only if neither yields
    a name — so a known channel is never wrongly reported as 'not configured'."""
    if TWITCH_CHANNEL:
        return TWITCH_CHANNEL
    url = _TWITCH_CHAT_URL_OVERRIDE
    if url and "CHANNEL" not in url:
        m = _TWITCH_CHANNEL_IN_URL.search(url)
        if m:
            return m.group(1)
    return ""


def twitch_chat_url() -> str:
    """Twitch chat popout URL, or '' if no channel is configured (resolved from
    JARVIS_TWITCH_CHANNEL or parsed from TWITCH_CHAT_URL)."""
    ch = twitch_channel()
    if ch:
        return f"https://www.twitch.tv/popout/{ch}/chat"
    # An explicit non-placeholder override we couldn't parse a channel from still
    # opens (don't regress a custom full URL).
    if _TWITCH_CHAT_URL_OVERRIDE and "CHANNEL" not in _TWITCH_CHAT_URL_OVERRIDE:
        return _TWITCH_CHAT_URL_OVERRIDE
    return ""

# --- App launch ---
# Full command line to launch Valorant via the Riot Client. Set this in .env to
# match your install (see .env.example). NO hardcoded default: an unset value
# makes launch_valorant fail HONESTLY rather than guess a path that may be wrong
# or truncate. The exe path may contain spaces unquoted — launch._split_command
# keeps it whole. Launch ONLY — Jarvis never sends input INTO the game (rule #2).
VALORANT_LAUNCH = _get("VALORANT_LAUNCH", "")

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

# OpenRouter — OpenAI-compatible gateway to many models. Key: https://openrouter.ai/keys
OPENROUTER_API_KEY = _get("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = _get("OPENROUTER_MODEL", "openai/gpt-4o-mini")
