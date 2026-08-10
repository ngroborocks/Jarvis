"""
The state bus — the single contract between the voice stack and the HUD overlay.

The voice loop (and brain/tts) call publish(...) / event(...) on state changes;
the overlay process reads the same file ~30-60x/second. They share nothing but
this JSON file, so:
  - the overlay can crash/restart without touching the voice stack,
  - the voice stack never imports pygame or blocks on rendering,
  - Phase 7 can move the overlay to the host and read this file over a bridge.

DEPENDENCY-FREE on purpose (stdlib only), like state.py — the voice loop, brain,
and tts must import and call this with zero risk of a missing optional package.

Writes are atomic (temp file in the same dir + os.replace) so a reader polling
mid-write never sees a half-written or empty file. Never raises into the caller.
"""

import json
import os
import tempfile
import threading
import time
from collections import deque

# Phase 8 knob: when the voice stack runs inside a VM, point JARVIS_STATE_FILE
# at a path on the host-shared folder so the host-side overlay can read it.
STATE_FILE = os.getenv("JARVIS_STATE_FILE") or os.path.join(
    tempfile.gettempdir(), "jarvis_state.json")

# Canonical pipeline states.
IDLE = "idle"
LISTENING = "listening"
THINKING = "thinking"
SPEAKING = "speaking"

# Badge text per state (top bar).
BADGE = {
    IDLE: "STANDBY",
    LISTENING: "LISTENING",
    THINKING: "PROCESSING",
    SPEAKING: "SPEAKING",
}

_MAX_EVENTS = 30                      # ring-buffer cap kept in the state file

_lock = threading.Lock()
_events: deque = deque(maxlen=_MAX_EVENTS)
_last = {
    "state": IDLE,
    "user_text": "",
    "jarvis_text": "",
    "model": "",
    "phase": "Phase 5",
    "mic_level": 0.0,             # 0..1 live audio envelope (mic when listening, TTS when speaking)
    "tokens_per_sec": 0.0,        # real, from the last Ollama response
    "latency_ms": 0,             # real, last turn model round-trip
    "cpu_pct": None,
    "ram_pct": None,
    "gpu_temp": None,
    "vram_used_mb": None,
    "vram_total_mb": None,
    "objective": {"label": "STANDBY", "pct": 100},
    "tasks": [],                  # [{"label", "pct", "status"}] — agent task board
    "events": [],
    "ts": 0.0,
}


def _write_locked() -> None:
    """Atomically write the current _last snapshot. Caller holds _lock."""
    _last["events"] = list(_events)
    _last["ts"] = time.time()
    try:
        d = os.path.dirname(STATE_FILE)
        fd, tmp = tempfile.mkstemp(prefix=".jarvis_state.", dir=d)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(_last, f)
            os.replace(tmp, STATE_FILE)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
    except Exception:
        pass


def publish(state: str | None = None, **fields) -> None:
    """
    Update the shared state. Pass `state` to change the pipeline state and/or any
    known field (user_text, jarvis_text, model, phase, mic_level, tokens_per_sec,
    latency_ms, cpu_pct, ram_pct, gpu_temp, vram_used_mb, vram_total_mb,
    objective). Unspecified fields keep their previous value. Never raises.
    """
    try:
        with _lock:
            if state is not None:
                _last["state"] = state
            for k, v in fields.items():
                if k in _last:
                    _last[k] = v
            _write_locked()
    except Exception:
        pass


def event(msg: str) -> None:
    """Append a timestamped telemetry event (real pipeline activity) and flush."""
    try:
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        with _lock:
            _events.append(line)
            _write_locked()
    except Exception:
        pass


def set_mic_level(level: float) -> None:
    """Hot path: update only the live audio envelope. Cheap, atomic, never raises."""
    try:
        with _lock:
            _last["mic_level"] = max(0.0, min(1.0, float(level)))
            _write_locked()
    except Exception:
        pass


def _default() -> dict:
    d = {
        "state": IDLE, "user_text": "", "jarvis_text": "", "model": "",
        "phase": "Phase 5", "mic_level": 0.0, "tokens_per_sec": 0.0,
        "latency_ms": 0, "cpu_pct": None, "ram_pct": None, "gpu_temp": None,
        "vram_used_mb": None, "vram_total_mb": None,
        "objective": {"label": "STANDBY", "pct": 100}, "tasks": [],
        "events": [], "ts": 0.0,
    }
    return d


_last_read: dict | None = None      # last successfully-read overlay state


def read() -> dict:
    """Overlay side: read the current state. Never crashes the overlay on a
    missing / locked / partially-written state file — returns the LAST-KNOWN good
    state (or the idle default before any successful read), so the overlay keeps
    rendering smoothly instead of crashing or flickering to idle. A deliberate
    KeyboardInterrupt is left to propagate so the overlay can quit cleanly (the
    run loop handles it)."""
    global _last_read
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        out = _default()
        out.update({k: data.get(k, out[k]) for k in out})
        _last_read = out
        return out
    except Exception:
        return dict(_last_read) if _last_read is not None else _default()


def current_state() -> str:
    """In-process current state (no file read) — for the voice side's own threads."""
    return _last["state"]


def badge_text(state: str) -> str:
    return BADGE.get(state, str(state).upper())
