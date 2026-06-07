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

import threading

from RealtimeSTT import AudioToTextRecorder

from voice.gpu import resolve_device


def make_recorder(
    device,
    whisper_model: str = "small",
    wake_word_model_paths: str | None = None,
    sensitivity: float = 0.35,
    post_speech_silence: float = 1.3,
):
    """
    Build a configured AudioToTextRecorder.

    device: a GPU index (int) from the role map, or the string "cpu".
    post_speech_silence: seconds of silence before STT decides you're done
        talking. Higher = more time to pause mid-thought without being cut off
        (bumped from RealtimeSTT's ~0.7s default). [FLAG — tune on hardware.]
    """
    fw_device, gpu_index = resolve_device(device)   # falls back to CPU if torch has no CUDA

    # faster-whisper "small" is a sane speed/quality default for an 8GB+ card;
    # drop to "base.en" if latency is bad, or bump to "medium" with headroom.
    return AudioToTextRecorder(
        model=whisper_model,
        device=fw_device,
        gpu_device_index=gpu_index,
        wakeword_backend="openwakeword",
        openwakeword_model_paths=wake_word_model_paths,
        wake_words_sensitivity=sensitivity,
        wake_word_buffer_duration=1.0,
        post_speech_silence_duration=post_speech_silence,
    )


def listen_for_followup(recorder, timeout: float) -> str | None:
    """
    Listen for one utterance without requiring the wake word.

    Temporarily clears recorder.wake_words so AudioToTextRecorder skips
    wake-word detection and starts transcribing immediately.

    [FLAG – verify on hardware. If follow-up is never captured:
      1. Check recorder.wake_words is mutable at runtime (not frozen at init).
      2. Try setting recorder.wakeword_backend = None temporarily instead.
      3. If a timed-out thread races with the next wake-word call, add
         recorder.abort() in the finally block before restoring wake_words
         (verify the method exists in your installed RealtimeSTT version).]
    """
    result: list[str] = []
    done = threading.Event()
    orig_wake_words = getattr(recorder, "wake_words", None)

    def _listen() -> None:
        text = recorder.text()
        if text and text.strip():
            result.append(text.strip())
        done.set()

    try:
        recorder.wake_words = ""
        t = threading.Thread(target=_listen, daemon=True)
        t.start()
        done.wait(timeout=timeout)
    finally:
        if orig_wake_words is not None:
            recorder.wake_words = orig_wake_words

    return result[0] if result else None
