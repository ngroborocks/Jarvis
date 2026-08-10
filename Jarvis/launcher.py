"""
GPU detection and role assignment utilities.

Used by supervisor.py on every startup. Kept as a pure utility module
(no main(), no imports of voice/brain) so it stays dependency-light and
can be imported from tests or future tooling without side-effects.

It DOES, deliberately, load `.env` into the process environment on import —
because the Supervisor imports launcher before anything else, and several
modules (notably the PROTECTED brain/llm.py) read env vars like OLLAMA_MODEL at
import time. Without this, the brain would silently fall back to its old default
model whenever OLLAMA_MODEL lives only in .env. This is the earliest
non-protected chokepoint to fix that ordering bug. Real OS env vars still win.
"""

# Load .env FIRST, before any module that reads OLLAMA_MODEL / JARVIS_* at import
# time (brain/llm.py is protected and can't do this itself). Best-effort.
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

import subprocess


# ---------------------------------------------------------------------------
# GPU detection + role assignment  (the "adapt to 1/2/3 cards" requirement)
# ---------------------------------------------------------------------------
def detect_gpus():
    """Return [(index, name, vram_mb), ...] via nvidia-smi (empty if none)."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,name,memory.total",
             "--format=csv,noheader,nounits"],
            text=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        idx, name, vram = [x.strip() for x in line.split(",")]
        gpus.append((int(idx), name, int(vram)))
    return gpus


def assign_roles(gpus):
    """Pick which card runs the LLM and which runs the voice stack."""
    if not gpus:
        return {"llm": "cpu", "voice": "cpu", "note": "no GPU - CPU only"}
    if len(gpus) == 1:
        i = gpus[0][0]
        return {"llm": i, "voice": i, "note": "single GPU, shared"}
    # 2+ cards: biggest = LLM brain, smallest = voice stack (avoids bottlenecking
    # the fast card on the slow one - see spec sec.2).
    biggest = max(gpus, key=lambda g: g[2])[0]
    smallest = min(gpus, key=lambda g: g[2])[0]
    return {"llm": biggest, "voice": smallest,
            "note": "LLM on biggest card, voice on smallest"}


def print_llm_pinning(roles, gpus) -> None:
    """
    Print a hint about pinning the LLM to its assigned card.

    The voice stack runs IN THIS PROCESS and is pinned via the STT/TTS gpu_index
    args. Ollama runs as a SEPARATE server, so it can only be pinned by setting
    CUDA_VISIBLE_DEVICES before `ollama serve` starts — we can't do that from here.
    The Supervisor prints this hint; actually wiring it is a future ops task.
    """
    if not gpus or roles["llm"] == roles["voice"]:
        return
    print(f"[hint] To pin the LLM to GPU {roles['llm']}, start Ollama with "
          f"CUDA_VISIBLE_DEVICES={roles['llm']} (e.g. set it, then `ollama serve`).")
