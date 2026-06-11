"""
Ears: wake word + speech-to-text via RealtimeSTT (faster-whisper + openWakeWord).

ISOLATED EXTERNAL SERVICE (CLAUDE.md hard rule #4). Everything RealtimeSTT-
specific lives in this one factory so the engine is swappable and so the bits
most likely to drift are easy to find and test.

Param names below were verified against RealtimeSTT's docs/configuration.md and
audio_recorder.py while building Phase 0, but VERIFY ON HARDWARE:
  - wakeword_backend="openwakeword" (MIT, no Picovoice key; "hey jarvis" prebuilt)
  - openwakeword_model_paths=None -> openWakeWord loads its bundled pretrained
    models, which include "hey jarvis". If detection is flaky, download the
    hey_jarvis .onnx and pass its path here.  [FLAG]
  - device / gpu_device_index come from the GPU role map (launcher.assign_roles).
"""

import os
import threading

from RealtimeSTT import AudioToTextRecorder

from state import STOP
from voice.gpu import resolve_device


def make_recorder(
    device,
    whisper_model: str | None = None,
    wake_word_model_paths: str | None = None,
    sensitivity: float = 0.35,
    post_speech_silence: float | None = None,
):
    """
    Build a configured AudioToTextRecorder.

    device: a GPU index (int) from the role map, or the string "cpu".

    Latency/accuracy tuning (env-overridable, .env):
      JARVIS_STT_MODEL   default "small.en" — English-only Whisper is BOTH faster
                         and more accurate for English than multilingual "small"
                         (the old default), which fixes most "sometimes wrong"
                         transcripts. Bump to "medium.en" for accuracy, drop to
                         "base.en" for speed.
      JARVIS_STT_SILENCE default 1.0 — seconds of silence before STT decides
                         you're done talking. This is the biggest chunk of the
                         perceived "transcription lag"; was 1.3. Lower = snappier,
                         but cuts you off sooner mid-pause.
      JARVIS_STT_DEVICE  auto | cpu | cuda | <index>  (see voice/gpu.py)

    compute_type: float16 on GPU (native tensor-core path, fastest), int8 on CPU.
    """
    import inspect

    fw_device, gpu_index = resolve_device(device, env_override="JARVIS_STT_DEVICE")
    # large-v3-turbo default: large-v3 accuracy at ~8x its speed, ~1.6GB fp16 —
    # best slang/casual-speech recognition that fits the 4070 Ti. Falls back
    # at runtime (below) if the installed faster-whisper doesn't know it.
    model = whisper_model or os.getenv("JARVIS_STT_MODEL", "large-v3-turbo")
    silence = post_speech_silence if post_speech_silence is not None else \
        float(os.getenv("JARVIS_STT_SILENCE", "1.0"))
    compute = "float16" if fw_device == "cuda" else "int8"

    # First-words clipping (both env-tunable):
    #   wake_word_buffer_duration — trims "hey jarvis" out of the recording;
    #   too high also eats the first words. 0.2s (was 0.4, originally 1.0).
    #   pre_recording_buffer_duration — rolling buffer from BEFORE voice onset
    #   is detected; 3.0s keeps early speech intact.
    wake_buf = float(os.getenv("JARVIS_STT_WAKEBUFFER", "0.2"))
    pre_buf = float(os.getenv("JARVIS_STT_PREBUFFER", "3.0"))

    # Vocabulary bias: Whisper honors an initial prompt as "style/context",
    # which pulls modern phrases + Neil's proper nouns toward correct spellings.
    vocab = os.getenv("JARVIS_STT_VOCAB", "")
    initial_prompt = (
        "Casual modern conversation with a voice assistant named Jarvis. "
        "Common terms: Jarvis, sir, Grok, Claude, Ollama, qwen, Gemini, "
        "Valorant, OBS, Twitch, Discord, Spotify, GitHub, VRAM, GPU, IPO, "
        "SpaceX, crypto, rizz, sus, lowkey, no cap, fr, bet, GG, vibe, "
        "cooked, goated." + (f" Also: {vocab}." if vocab else ""))

    print(f"[stt] model={model} device={fw_device} compute={compute} "
          f"silence={silence}s wake_buf={wake_buf}s pre_buf={pre_buf}s")

    kwargs = dict(
        model=model,
        device=fw_device,
        gpu_device_index=gpu_index,
        compute_type=compute,
        beam_size=5,
        initial_prompt=initial_prompt,
        wakeword_backend="openwakeword",
        openwakeword_model_paths=wake_word_model_paths,
        wake_words_sensitivity=sensitivity,
        wake_word_buffer_duration=wake_buf,
        pre_recording_buffer_duration=pre_buf,
        post_speech_silence_duration=silence,
    )
    # Rule #4: filter kwargs against the INSTALLED RealtimeSTT signature so a
    # version that lacks a parameter (e.g. initial_prompt) degrades gracefully
    # instead of crashing at boot.
    accepted = inspect.signature(AudioToTextRecorder.__init__).parameters
    dropped = [k for k in kwargs if k not in accepted]
    if dropped:
        print(f"[stt] note: installed RealtimeSTT lacks {dropped} — skipped")
    filtered = {k: v for k, v in kwargs.items() if k in accepted}
    # Safety ladder: an unknown model or failed download must not kill boot.
    # small.en is the known-cached last resort (it has run on this machine).
    ladder = [model] + [m for m in ("medium.en", "small.en") if m != model]
    last_err = None
    for i, m in enumerate(ladder):
        filtered["model"] = m
        try:
            return AudioToTextRecorder(**filtered)
        except Exception as e:
            last_err = e
            if i < len(ladder) - 1:
                print(f"[stt] {m!r} failed ({e}) — falling back to {ladder[i + 1]!r}")
    raise last_err


def listen_for_followup(recorder, timeout: float) -> str | None:
    """
    Listen for one utterance without requiring the wake word.

    Temporarily clears recorder.wake_words so AudioToTextRecorder skips
    wake-word detection and starts transcribing immediately.

    Returns None on timeout OR if STOP fires (so a mid-conversation F9 ends the
    follow-up chain immediately instead of waiting out the full timeout).

    On exit we abort the background recorder thread so it does NOT stay blocked
    inside recorder.text() — otherwise the orphan would still be reading when the
    outer loop calls recorder.text() again, giving two concurrent reads on one
    recorder (the bug this fix closes).

    [FLAG – verify on hardware. If follow-up is never captured:
      1. Check recorder.wake_words is mutable at runtime (not frozen at init).
      2. Try setting recorder.wakeword_backend = None temporarily instead.
      3. recorder.abort() is assumed to exist in your installed RealtimeSTT
         version; if not, swap for the correct cancel/stop call.]
    """
    import time as _time
    _time.sleep(0.15)        # let the just-unmuted mic stream settle — without
    # this the first follow-up capture sometimes starts deaf (Neil's "doesn't
    # listen after talking back to me").
    result: list[str] = []
    done = threading.Event()
    orig_wake_words = getattr(recorder, "wake_words", None)

    def _listen() -> None:
        try:
            text = recorder.text()
            if text and text.strip():
                result.append(text.strip())
        finally:
            done.set()

    try:
        recorder.wake_words = ""
        t = threading.Thread(target=_listen, daemon=True)
        t.start()
        # Wake on speech, timeout, or STOP — poll so STOP can break us out early.
        deadline = timeout
        step = 0.1
        while deadline > 0 and not done.is_set():
            if STOP.is_set():
                break
            done.wait(timeout=min(step, deadline))
            deadline -= step
    finally:
        # Free the recorder for the next read: abort the in-flight capture so the
        # _listen thread doesn't stay blocked inside recorder.text().
        if not done.is_set():
            abort = getattr(recorder, "abort", None)
            if callable(abort):
                try:
                    abort()
                except Exception as e:
                    print(f"[stt] follow-up abort failed: {e}")
        if orig_wake_words is not None:
            recorder.wake_words = orig_wake_words

    return result[0] if result else None
