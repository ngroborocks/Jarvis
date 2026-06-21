"""
Content-creative batch tests — translate, transcribe, and skill wiring.

Fully offline: the Ollama one-shot and the Whisper model are monkeypatched, so
no model loads and nothing hits the network. Failure paths (missing args, model
down, missing/protected file, empty result) are tested explicitly. Run:
    python -m tests.test_skills_content
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry, bootstrap, translate, transcribe  # noqa: F401
from skills import registry as skill_registry


# --- translate ---------------------------------------------------------------
def test_translate_parse_and_run():
    translate._oneshot = lambda prompt: "buongiorno"
    out = translate.translate("good morning to Italian")
    assert "In Italian" in out and "buongiorno" in out
    print("ok  translate: parses target language + returns translation")


def test_translate_missing_parts():
    assert "which language" in translate.translate("hello").lower()
    assert "What would you like" in translate.translate("")
    print("ok  translate: missing language/text -> spoken prompt")


def test_translate_model_down():
    def _boom(prompt):
        raise RuntimeError("connection refused")
    translate._oneshot = _boom
    try:
        registry.run("translate", "hi to French")
        assert False, "expected ToolError"
    except registry.ToolError as e:
        assert "local model" in str(e)
    print("ok  translate: model down -> ToolError, no traceback")


def test_translate_empty_reply():
    translate._oneshot = lambda prompt: "   "
    assert "nothing back" in translate.translate("x to German")
    print("ok  translate: empty model reply -> explicit line, never silent")


# --- transcribe --------------------------------------------------------------
def test_transcribe_missing_and_protected():
    assert "Which audio file" in transcribe.transcribe_file("")
    # A path inside the protected Jarvis folder is refused (rule #8).
    out = transcribe.transcribe_file(r"C:\Users\NEILG\Desktop\Jarvis\secret.wav")
    assert "rule eight" in out
    print("ok  transcribe: empty asks; protected path refused (rule #8)")


def test_transcribe_missing_file():
    out = transcribe.transcribe_file(r"C:\Users\NEILG\nope_not_here_12345.wav")
    assert "can't find that file" in out
    print("ok  transcribe: missing file -> spoken line")


def test_transcribe_happy_and_empty(tmpfile=None):
    # Create a real temp file so the existence check passes; transcriber is fake.
    import tempfile
    p = os.path.join(tempfile.mkdtemp(), "clip.wav")
    open(p, "wb").close()
    transcribe._MODEL = None
    transcribe._get_transcriber = lambda: (lambda path: "hello there sir")
    assert "hello there sir" in transcribe.transcribe_file(p)
    transcribe._get_transcriber = lambda: (lambda path: "")
    assert "came back empty" in transcribe.transcribe_file(p)
    print("ok  transcribe: happy path + empty-result (never silent)")


def test_transcribe_model_load_error():
    import tempfile
    p = os.path.join(tempfile.mkdtemp(), "clip.wav")
    open(p, "wb").close()

    def _boom():
        raise RuntimeError("no ctranslate2")
    transcribe._MODEL = None
    transcribe._get_transcriber = _boom
    try:
        registry.run("transcribe_file", p)
        assert False, "expected ToolError"
    except registry.ToolError as e:
        assert "transcription model" in str(e)
    print("ok  transcribe: model load error -> ToolError, no traceback")


# --- wiring ------------------------------------------------------------------
def test_content_skill_wiring():
    bootstrap.register_all()
    disc = skill_registry.discover()
    assert disc["translation"].tools == ("translate",)
    assert disc["transcription"].tools == ("transcribe_file",)
    for t in ("translate", "transcribe_file"):
        tool = registry.get(t)
        assert tool is not None and not tool.gated  # local, ungated
    # Smart-lane skills are fleshed (no stub marker) but carry no backing tool.
    from brain import agent
    for name in ("brainstorm", "writing", "editing", "naming", "image-prompt",
                 "video-prep"):
        s = disc[name]
        assert s.tools == ()
        assert "Status:** stub" not in s.load(), f"{name} still a stub"
    # Neither local-model tool is exposed to the local model (no recursion).
    assert "translate" not in agent._SAFE_TOOLS
    assert "transcribe_file" not in agent._SAFE_TOOLS
    print("ok  content skills wired; smart-lane skills fleshed; no recursion")


_TESTS = [
    test_translate_parse_and_run,
    test_translate_missing_parts,
    test_translate_model_down,
    test_translate_empty_reply,
    test_transcribe_missing_and_protected,
    test_transcribe_missing_file,
    test_transcribe_happy_and_empty,
    test_transcribe_model_load_error,
    test_content_skill_wiring,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} CONTENT-CREATIVE-BATCH TESTS PASSED")
