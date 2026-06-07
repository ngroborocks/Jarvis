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

from state import STOP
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

    Device selection (see voice/gpu.py): controlled by JARVIS_STT_DEVICE in .env.
      auto (default) -> GPU role map (all-GPU; fits alongside Ollama on a 12GB card)
      cpu            -> force CPU. Use this if RealtimeSTT's faster-whisper child
                        process crashes with BrokenPipeError (WinError 109) — on
                        some Windows driver/CUDA combos the CUDA pipe to the child
                        dies and takes the session down. CPU small is ~1-2s.
    """
    fw_device, gpu_index = resolve_device(device, env_override="JARVIS_STT_DEVICE")

    # faster-whisper "small" is a sane speed/quality default.
    # Drop to "base.en" if startup is slow; bump to "medium" if accuracy suffers.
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
