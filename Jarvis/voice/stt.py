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

from RealtimeSTT import AudioToTextRecorder

from voice.gpu import resolve_device


def make_recorder(
    device,
    whisper_model: str = "small",
    wake_word_model_paths: str | None = None,
    sensitivity: float = 0.35,
):
    """
    Build a configured AudioToTextRecorder.

    device: a GPU index (int) from the role map, or the string "cpu".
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
    )
