"""
Mouth: text-to-speech via Kokoro-82M.

ISOLATED EXTERNAL SERVICE (CLAUDE.md hard rule #4). Swap freely - a Piper
fallback is sketched at the bottom. The Kokoro call signature was verified
against current docs (KPipeline(lang_code=...), iterate pipe(text, voice=...)
yielding (graphemes, phonemes, audio) at 24 kHz), but VERIFY ON HARDWARE.

Needs the espeak-ng system binary installed (Kokoro's phonemizer backend).
"""

from state import STOP


def make_speaker(device):
    """
    Build a speak(text) function.

    device: a GPU index (int) from the role map, or the string "cpu".
    """
    import numpy as np
    import sounddevice as sd
    from kokoro import KPipeline

    from voice.gpu import resolve_device

    dev_str, index = resolve_device(device)
    kok_device = dev_str if dev_str == "cpu" else f"cuda:{index}"

    # Newer Kokoro accepts device=; older builds infer it. Don't hard-fail the
    # whole assistant on a signature mismatch - fall back to default device.  [FLAG]
    try:
        pipe = KPipeline(lang_code="b", device=kok_device)   # 'b' = British English
    except TypeError:
        pipe = KPipeline(lang_code="b")

    voice = "bm_george"                       # British male — try bm_lewis too

    def speak(text: str) -> None:
        for _, _, audio in pipe(text, voice=voice):
            if STOP.is_set():                 # STOP cuts speech mid-sentence
                sd.stop()
                break
            sd.play(np.asarray(audio), 24000)
            sd.wait()

    return speak

    # --- Piper fallback (dead simple, no GPU): ---
    # import subprocess
    # def speak(text):
    #     subprocess.run(["piper", "--model", "en_US-amy-medium.onnx",
    #                     "--output_file", "out.wav"], input=text, text=True)
    #     # then play out.wav with sounddevice / winsound
