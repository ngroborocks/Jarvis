"""
Startup .env load-order fix (feat/local-screen-routing).

The brain ran the WRONG model: brain/llm.py reads OLLAMA_MODEL at import time with
no load_dotenv, and in supervisor's import order nothing loaded .env first — so
the conversational brain fell back to the old default (llama3.1:8b) even though
.env said qwen3:14b. launcher.py (supervisor's first import, non-protected) now
loads .env before anything reads it. Proven here in clean subprocesses so it
doesn't depend on the ambient environment. Run:  python -m tests.test_model_env_load
"""

import os
import subprocess
import sys
import tempfile

JARVIS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(code: str, env_dir: str) -> str:
    env = dict(os.environ)
    env.pop("OLLAMA_MODEL", None)          # ONLY a .env may provide the model
    env["PYTHONPATH"] = JARVIS
    proc = subprocess.run([sys.executable, "-c", code], cwd=env_dir, env=env,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def test_bug_without_launcher_brain_falls_back_to_old_model():
    """Control: importing brain.llm with nobody loading .env => old default."""
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, ".env"), "w", encoding="utf-8") as f:
            f.write("OLLAMA_MODEL=qwen3:14b\n")
        out = _run("from brain import llm; print(llm.MODEL)", d)
        assert out == "llama3.1:8b", f"expected old default, got {out!r}"
    print("ok  control: without the .env-load fix the brain resolves the OLD model")


def test_launcher_loads_env_so_brain_resolves_configured_model():
    """Fix: importing launcher first (as supervisor does) loads .env, so the
    brain resolves the configured model from .env, not the old default."""
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, ".env"), "w", encoding="utf-8") as f:
            f.write("OLLAMA_MODEL=qwen3:14b\n")
        out = _run("import launcher\nfrom brain import llm\nprint(llm.MODEL)", d)
        assert out == "qwen3:14b", f"expected configured model, got {out!r}"
    print("ok  launcher loads .env so the brain resolves the CONFIGURED model")


def test_real_os_env_var_still_wins():
    """A real OS env var must still take precedence over .env."""
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, ".env"), "w", encoding="utf-8") as f:
            f.write("OLLAMA_MODEL=qwen3:14b\n")
        env = dict(os.environ)
        env["OLLAMA_MODEL"] = "qwen3:8b"   # OS env should win over the .env file
        env["PYTHONPATH"] = JARVIS
        proc = subprocess.run(
            [sys.executable, "-c", "import launcher\nfrom brain import llm\nprint(llm.MODEL)"],
            cwd=d, env=env, capture_output=True, text=True, timeout=120)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "qwen3:8b", proc.stdout
    print("ok  a real OS env var still wins over .env")


_TESTS = [
    test_bug_without_launcher_brain_falls_back_to_old_model,
    test_launcher_loads_env_so_brain_resolves_configured_model,
    test_real_os_env_var_still_wins,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} MODEL-ENV-LOAD TESTS PASSED")
