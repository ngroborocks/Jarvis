"""
Transcription (Content-creative batch).

Turn an audio file into text by REUSING the faster-whisper stack the voice loop
already depends on (`JARVIS_STT_MODEL`). Read-only: it reads an audio file and
returns text; it writes nothing. Local — no network, no spend.

The model is heavy, so it is created lazily and cached, on CPU/int8 by default
(`JARVIS_TRANSCRIBE_DEVICE` to override) to avoid fighting the live STT model for
the GPU. The transcriber is injectable (`_get_transcriber`) so tests run offline
without loading a model.

Rule #8: refuses any path inside the protected Jarvis folder. Every failure
(missing file, unreadable audio, model load error, empty result) returns an
explicit spoken line — never a silent empty, never an uncaught traceback.

Kept OUT of `_SAFE_TOOLS`: it's an explicit "transcribe this file" action.
"""

import os

from tools import registry
from security.paths import is_protected_path

_MODEL = None


def _get_transcriber():
    """Lazily build + cache a faster-whisper model. Returns a transcribe(path)->str."""
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    from faster_whisper import WhisperModel
    name = os.getenv("JARVIS_STT_MODEL", "large-v3-turbo")
    device = os.getenv("JARVIS_TRANSCRIBE_DEVICE", "cpu")
    compute = "float16" if device == "cuda" else "int8"
    model = WhisperModel(name, device=device, compute_type=compute)

    def _run(path: str) -> str:
        segments, _info = model.transcribe(path)
        return " ".join(seg.text.strip() for seg in segments).strip()

    _MODEL = _run
    return _MODEL


def transcribe_file(path: str) -> str:
    """Transcribe an audio file to text (read-only, local)."""
    path = (path or "").strip().strip('"')
    if not path:
        return "Which audio file should I transcribe, sir?"
    if is_protected_path(path):
        return ("I won't touch files inside my own project folder, sir "
                "(rule eight).")
    if not os.path.exists(path):
        return f"I can't find that file, sir: {path}."
    try:
        transcriber = _get_transcriber()
    except Exception as e:                       # faster-whisper / model load
        raise registry.ToolError(
            f"I couldn't load the transcription model, sir: {e}") from e
    try:
        text = transcriber(path)
    except Exception as e:                       # unreadable / unsupported audio
        raise registry.ToolError(
            f"I couldn't transcribe that file, sir: {e}") from e
    if not text:
        return "I transcribed it, sir, but it came back empty — no speech detected."
    return f"Transcription, sir: {text}"


# LOCAL, read-only — explicit "transcribe this file" trigger; not in _SAFE_TOOLS.
registry.register("transcribe_file", transcribe_file,
                  description="Transcribe an audio file to text via faster-whisper "
                              "(local, read-only; explicit trigger).")
