"""
Live microphone input level (RMS, 0..1) for the HUD's SIGNAL gauge, listening
pulse, and radar blips.

ISOLATED behind one function (CLAUDE.md rule #4) because reading a live input
level alongside RealtimeSTT is the one part of Phase 5 I could not verify without
the hardware. The fallback ladder:

  (a) If RealtimeSTT exposes a usable level attribute, prefer it (cheapest, no
      second stream).  [FLAG: attribute name unverified across versions.]
  (b) Else open a SEPARATE low-rate shared-mode sounddevice InputStream and keep
      a rolling RMS. On Windows WASAPI shared mode a second reader on the same
      device is normally allowed.  [FLAG: verify it doesn't fight RealtimeSTT.]
  (c) If both fail, level() returns None and the caller treats the signal as
      cosmetic (a state-derived envelope), clearly marked as such.

Everything here is best-effort and never raises into the voice loop. sounddevice
and numpy are imported lazily so a missing dep can't break the always-on stack.
"""

import threading


class MicLevelMonitor:
    """Background RMS sampler. Start once; call .level() cheaply each frame."""

    def __init__(self, recorder=None):
        self._recorder = recorder
        self._level = 0.0
        self._lock = threading.Lock()
        self._stream = None
        self._mode = "none"           # "recorder" | "stream" | "none"
        self._started = False

    # --- (a) try RealtimeSTT's own level, if any version exposes one ---
    def _recorder_level(self):
        if self._recorder is None:
            return None
        for attr in ("audio_level", "input_level", "level", "last_audio_level"):
            v = getattr(self._recorder, attr, None)
            if isinstance(v, (int, float)):
                # Heuristic normalize: some report 0..1, some 0..32768.
                return max(0.0, min(1.0, v / 32768.0 if v > 1.5 else float(v)))
        return None

    def start(self):
        """Probe (a) then set up (b). Safe to call once; degrades to 'none'."""
        if self._started:
            return
        self._started = True
        if self._recorder_level() is not None:
            self._mode = "recorder"
            return
        try:
            import numpy as np
            import sounddevice as sd

            def _cb(indata, frames, t, status):           # runs on PortAudio thread
                try:
                    rms = float(np.sqrt(np.mean(np.square(indata, dtype="float64"))))
                    # map RMS (~0..0.3 for speech) to 0..1 with a little headroom
                    lvl = max(0.0, min(1.0, rms * 3.5))
                    with self._lock:
                        # light smoothing so the gauge isn't jumpy
                        self._level = self._level * 0.6 + lvl * 0.4
                except Exception:
                    pass

            self._stream = sd.InputStream(channels=1, samplerate=16000,
                                          blocksize=1024, callback=_cb)
            self._stream.start()
            self._mode = "stream"
        except Exception as e:
            print(f"[audio_level] live mic level unavailable ({e}); "
                  f"SIGNAL will be cosmetic.")
            self._mode = "none"

    def level(self):
        """Return 0..1 live level, or None if no real source is available."""
        if self._mode == "recorder":
            return self._recorder_level()
        if self._mode == "stream":
            with self._lock:
                return self._level
        return None

    def available(self) -> bool:
        return self._mode in ("recorder", "stream")

    def stop(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
