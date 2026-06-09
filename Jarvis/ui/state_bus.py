"""
The state bus — the one contract between the voice stack and the UI overlay.

The voice loop calls publish(...) on every state change; the overlay process
reads the same file ~30x/second. They share nothing but this JSON file, so:
  - the overlay can crash/restart without touching the voice stack,
  - the voice stack never imports pygame or blocks on rendering,
  - Phase 7 can move the overlay to the host and pipe this file over a bridge.

DEPENDENCY-FREE on purpose (stdlib only), like state.py — the voice loop must be
able to import and call this with zero risk of a missing optional package.

Writes are atomic (temp file in the same dir + os.replace) so a reader polling
mid-write never sees a half-written or empty file.
"""

import json
import os
import tempfile
import time

# Live in the OS temp dir, NOT the project folder (CLAUDE.md rule #8 keeps Jarvis
# out of its own tree; the overlay is a separate process that only needs a shared
# scratch location). A fixed name so the reader knows where to look.
STATE_FILE = os.path.join(tempfile.gettempdir(), "jarvis_state.json")

# Canonical states the sphere + badge react to.
IDLE = "idle"
LISTENING = "listening"
THINKING = "thinking"
SPEAKING = "speaking"

# Human-readable badge text per state (top-right of the overlay).
BADGE = {
    IDLE: "ALWAYS LISTENING",
    LISTENING: "LISTENING",
    THINKING: "PROCESSING",
    SPEAKING: "SPEAKING",
}

# In-process cache of the last full state so publish() can update just one field
# (e.g. only the state, keeping the last conversation text) without the caller
# having to resend everything.
_last = {
    "state": IDLE,
    "user_text": "",
    "jarvis_text": "",
    "model": "",
    "phase": "",
    "gpu_temp": None,
    "vram_used_mb": None,
    "vram_total_mb": None,
    "ts": 0.0,
}


def publish(state: str | None = None, **fields) -> None:
    """
    Update the shared state file. Pass `state` to change the pipeline state and/or
    any of: user_text, jarvis_text, model, phase, gpu_temp, vram_used_mb,
    vram_total_mb. Unspecified fields keep their previous value.

    Never raises into the caller — a UI write failure must not disturb a voice
    turn, so any error is swallowed (best-effort telemetry).
    """
    try:
        if state is not None:
            _last["state"] = state
        for k, v in fields.items():
            if k in _last:
                _last[k] = v
        _last["ts"] = time.time()

        # Atomic write: temp file in the same directory, then os.replace().
        d = os.path.dirname(STATE_FILE)
        fd, tmp = tempfile.mkstemp(prefix=".jarvis_state.", dir=d)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(_last, f)
            os.replace(tmp, STATE_FILE)
        except Exception:
            # Clean up the temp file if the replace failed.
            try:
                os.remove(tmp)
            except OSError:
                pass
    except Exception:
        pass            # telemetry is never worth crashing a turn over


def read() -> dict:
    """
    Read the current state (overlay side). Returns a dict with all known keys;
    on any error (missing/half-written file) returns a safe idle default so the
    overlay renders something rather than crashing.
    """
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Backfill any missing keys so the overlay can index freely.
        out = dict(_default())
        out.update({k: data.get(k, out[k]) for k in out})
        return out
    except Exception:
        return _default()


def _default() -> dict:
    return {
        "state": IDLE,
        "user_text": "",
        "jarvis_text": "",
        "model": "",
        "phase": "",
        "gpu_temp": None,
        "vram_used_mb": None,
        "vram_total_mb": None,
        "ts": 0.0,
    }


def badge_text(state: str) -> str:
    return BADGE.get(state, state.upper())
