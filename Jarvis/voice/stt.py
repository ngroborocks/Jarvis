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
    fw_device, gpu_index = resolve_device(device, env_override="JARVIS_STT_DEVICE")
    model = whisper_model or os.getenv("JARVIS_STT_MODEL", "small.en")
    silence = post_speech_silence if post_speech_silence is not None else \
        float(os.getenv("JARVIS_STT_SILENCE", "1.0"))
    compute = "float16" if fw_device == "cuda" else "int8"

    # First-words clipping fix (two buffers, both env-tunable):
    #   wake_word_buffer_duration — audio trimmed around the wake word so "hey
    #   jarvis" itself isn't transcribed. We had 1.0s, which ALSO swallowed the
    #   first words spoken right after the wake word; 0.4s trims the phrase
    #   without eating speech.
    #   pre_recording_buffer_duration — rolling buffer kept from BEFORE voice
    #   onset is detected; 2.5s (default 1.0) means speech that starts before
    #   VAD reacts is still captured in full.
    wake_buf = float(os.getenv("JARVIS_STT_WAKEBUFFER", "0.4"))
    pre_buf = float(os.getenv("JARVIS_STT_PREBUFFER", "2.5"))
    print(f"[stt] model={model} device={fw_device} compute={compute} "
          f"silence={silence}s wake_buf={wake_buf}s pre_buf={pre_buf}s")

    return AudioToTextRecorder(
        model=model,
        device=fw_device,
        gpu_device_index=gpu_index,
        compute_type=compute,
        beam_size=5,
        wakeword_backend="openwakeword",
        openwakeword_model_paths=wake_word_model_paths,
        wake_words_sensitivity=sensitivity,
        wake_word_buffer_duration=wake_buf,
        pre_recording_buffer_duration=pre_buf,
        post_speech_silence_duration=silence,
    )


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
