"""
Mouth: text-to-speech — Edge neural voice (default) with Kokoro fallback.

ISOLATED EXTERNAL SERVICE (CLAUDE.md hard rule #4). Two backends behind one
speak(text) function, selected by JARVIS_TTS_BACKEND in .env:

  edge   (default) Microsoft Edge neural TTS via the edge-tts package.
         Voice JARVIS_TTS_VOICE (default en-GB-RyanNeural — deep British male,
         the closest free match to the film Jarvis). Needs internet; the MP3
         stream is decoded with soundfile (bundled libsndfile does MP3).
  kokoro fully local Kokoro-82M (bm_george). Loaded LAZILY — if Edge is working
         we never spend the VRAM/startup time on it.

If Edge fails (offline, service hiccup) the utterance falls back to Kokoro
automatically and Edge is retried on a later turn. Mic muting around speech is
handled by the caller (voice/loop.py _say — rule #5).

Live RMS of whatever is playing is published ~10x/s to the HUD state bus, so
the orb/waveform pulse with the actual audio either way.
"""

import asyncio
import io
import os
import time

import numpy as np

from state import STOP

_EDGE_VOICE = os.getenv("JARVIS_TTS_VOICE", "en-GB-RyanNeural")
_EDGE_RATE = os.getenv("JARVIS_TTS_RATE", "+0%")        # e.g. "+10%" to speed up
_BLOCK_S = 0.1                                          # level-publish window


def _publish_level(level: float) -> None:
    """Real TTS amplitude -> HUD sphere/SIGNAL during speaking. Best-effort."""
    try:
        from ui import state_bus
        state_bus.set_mic_level(max(0.0, min(1.0, level)))
    except Exception:
        pass


def _play_blocking(arr: "np.ndarray", sr: int) -> bool:
    """Play one clip; poll STOP and publish the CURRENT 100ms block's RMS while
    it plays so the HUD waveform tracks the real audio. Returns False if STOP
    cut it short."""
    import sounddevice as sd

    sd.play(arr, sr)
    t0 = time.monotonic()
    dur = len(arr) / sr
    while time.monotonic() - t0 < dur + 0.05:
        if STOP.is_set():
            sd.stop()
            _publish_level(0.0)
            return False
        i = int((time.monotonic() - t0) * sr)
        block = arr[i:i + int(sr * _BLOCK_S)]
        if len(block):
            _publish_level(float(np.sqrt(np.mean(np.square(block)))) * 4.0)
        time.sleep(0.05)
    return True


# --------------------------------------------------------------------------- #
# Edge backend                                                                 #
# --------------------------------------------------------------------------- #

async def _edge_fetch(text: str) -> bytes:
    import contextlib
    import edge_tts
    buf = bytearray()
    com = edge_tts.Communicate(text, _EDGE_VOICE, rate=_EDGE_RATE)
    gen = com.stream()
    try:
        async for chunk in gen:
            if chunk["type"] == "audio":
                buf.extend(chunk["data"])
            if STOP.is_set():
                break
    finally:
        # Close the generator even when STOP breaks us out mid-stream —
        # otherwise aiohttp leaves an unclosed session + pending task noise
        # at shutdown.
        with contextlib.suppress(Exception):
            await gen.aclose()
    return bytes(buf)


def _run_edge_fetch(text: str) -> bytes:
    """Run the async edge fetch to completion, whether or not an event loop is
    already running in this thread.

    `asyncio.run()` raises "asyncio.run() cannot be called from a running event
    loop" when a loop is already active (which was happening on every call and
    forcing the Kokoro fallback). When a loop is running we run the coroutine on
    a dedicated worker thread (which has no loop of its own); otherwise we take
    the simple direct path. Does NOT touch STT or GPU assignment."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_edge_fetch(text))        # no running loop: direct
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(lambda: asyncio.run(_edge_fetch(text))).result()


def _speak_edge(text: str) -> bool:
    """Speak via Edge neural TTS. Returns False on failure (caller falls back)."""
    import soundfile as sf
    mp3 = _run_edge_fetch(text)
    if STOP.is_set():
        return True                      # cut short on purpose; don't fall back
    if not mp3:
        return False
    arr, sr = sf.read(io.BytesIO(mp3), dtype="float32")
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    _play_blocking(arr, sr)
    _publish_level(0.0)
    return True


# --------------------------------------------------------------------------- #
# Kokoro backend (lazy)                                                        #
# --------------------------------------------------------------------------- #

def _make_kokoro(device):
    from kokoro import KPipeline
    from voice.gpu import resolve_device

    dev_str, index = resolve_device(device, env_override="JARVIS_TTS_DEVICE")
    kok_device = dev_str if dev_str == "cpu" else f"cuda:{index}"
    try:
        pipe = KPipeline(lang_code="b", device=kok_device)   # 'b' = British English
    except TypeError:
        pipe = KPipeline(lang_code="b")
    voice = "bm_george"                       # British male — local fallback voice

    def speak_kokoro(text: str) -> None:
        for _, _, audio in pipe(text, voice=voice):
            if STOP.is_set():
                _publish_level(0.0)
                return
            arr = np.asarray(audio, dtype="float32")
            if not _play_blocking(arr, 24000):
                return
        _publish_level(0.0)

    return speak_kokoro


# --------------------------------------------------------------------------- #
# Public factory                                                               #
# --------------------------------------------------------------------------- #

def make_speaker(device):
    """
    Build a speak(text) function.

    device: a GPU index (int) from the role map, or the string "cpu".
    Backend per .env JARVIS_TTS_BACKEND: edge (default) | kokoro.
    """
    backend = os.getenv("JARVIS_TTS_BACKEND", "edge").strip().lower()
    state = {"kokoro": None, "edge_failures": 0}

    def _kokoro_speak(text: str) -> None:
        if state["kokoro"] is None:
            print("[tts] loading Kokoro fallback voice...")
            state["kokoro"] = _make_kokoro(device)
        state["kokoro"](text)

    if backend == "kokoro":
        print("[tts] backend: kokoro (bm_george, local)")

        def speak(text: str) -> None:
            _kokoro_speak(text)
        return speak

    print(f"[tts] backend: edge neural voice {_EDGE_VOICE} "
          f"(falls back to Kokoro offline)")

    def speak(text: str) -> None:
        # After repeated Edge failures, skip straight to Kokoro for a while
        # (don't add Edge's timeout to every turn), retrying every 10th turn.
        if state["edge_failures"] >= 2 and state["edge_failures"] % 10 != 0:
            state["edge_failures"] += 1
            _kokoro_speak(text)
            return
        try:
            if _speak_edge(text):
                state["edge_failures"] = 0
                return
        except Exception as e:
            print(f"[tts] edge failed ({e}) — falling back to Kokoro")
        state["edge_failures"] += 1
        _kokoro_speak(text)

    return speak
