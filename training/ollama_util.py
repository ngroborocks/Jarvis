"""Small Ollama helpers shared by the trainer and the exporter.

Rules honoured here:
- Never delete or modify an existing model. We only `ollama stop` (unload from VRAM)
  and `ollama create` NEW tags prefixed `dryrun-`.
- Freeing VRAM before training unloads whatever is resident (so the 5090 is clear),
  without touching the model store on disk.
"""
from __future__ import annotations

import shutil
import subprocess


def _ollama() -> str:
    exe = shutil.which("ollama")
    return exe or "ollama"


# Windows default console encoding is cp1252, which crashes decoding Ollama's
# UTF-8 progress output. Force UTF-8 with replacement everywhere.
_ENC = {"encoding": "utf-8", "errors": "replace"}


def ps() -> str:
    try:
        return subprocess.run([_ollama(), "ps"], capture_output=True, text=True,
                              timeout=30, **_ENC).stdout or ""
    except Exception as e:  # noqa: BLE001
        return f"(ollama ps failed: {e})"


def resident_models() -> list[str]:
    """Names of models currently loaded (from `ollama ps`)."""
    out = ps()
    names = []
    for i, line in enumerate(out.splitlines()):
        if i == 0 or not line.strip():          # header / blank
            continue
        names.append(line.split()[0])
    return names


def free_vram() -> dict:
    """Unload every resident model so the 5090 VRAM is free. Returns a report."""
    before = ps()
    stopped = []
    for name in resident_models():
        try:
            subprocess.run([_ollama(), "stop", name], capture_output=True,
                           text=True, timeout=60, **_ENC)
            stopped.append(name)
        except Exception as e:  # noqa: BLE001
            stopped.append(f"{name} (stop failed: {e})")
    return {"ps_before": before, "stopped": stopped, "ps_after": ps()}


_ALLOWED_TAG_PREFIXES = ("dryrun-", "jarvis-brain-")


def create(tag: str, modelfile: str) -> subprocess.CompletedProcess:
    # Only ever CREATE new dryrun-*/jarvis-brain-* tags; never an existing model name.
    if not tag.startswith(_ALLOWED_TAG_PREFIXES):
        raise ValueError(f"refusing to create tag {tag!r} (not dryrun-/jarvis-brain-)")
    return subprocess.run([_ollama(), "create", tag, "-f", modelfile],
                          capture_output=True, text=True, timeout=1800, **_ENC)


def run_prompt(tag: str, prompt: str, timeout: int = 300) -> str:
    # stdin=DEVNULL so `ollama run` gets immediate EOF and exits after generating
    # instead of blocking in interactive mode (hangs to timeout otherwise).
    cp = subprocess.run([_ollama(), "run", tag, prompt],
                        capture_output=True, text=True, timeout=timeout,
                        stdin=subprocess.DEVNULL, **_ENC)
    return (cp.stdout or "") + (("\n[stderr]\n" + cp.stderr) if cp.stderr else "")
