#!/usr/bin/env python3
"""
Jarvis launcher (Phase 0).

Detects GPUs on every startup, assigns roles (1 card = shared; 2+ = biggest runs
the LLM, smallest runs the voice stack), then builds the voice pieces and runs
the wake -> STT -> LLM -> TTS loop.

Run:
    python launcher.py        (or:  python jarvis_phase0.py)
    -> say "Hey Jarvis", then talk. Ctrl+C to quit.
"""

import subprocess
import threading

from killswitch import watch_killswitch
from voice import stt, tts, loop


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


def print_llm_pinning(roles, gpus):
    """
    Explain how to actually pin the LLM to its card.

    The voice stack runs IN THIS PROCESS, so we pin it directly via the STT/TTS
    gpu index (see stt.make_recorder / tts.make_speaker) and must NOT touch this
    process's CUDA_VISIBLE_DEVICES - doing so would hide the voice card and remap
    indices. Ollama, by contrast, runs as a SEPARATE server, so it can only be
    pinned by setting CUDA_VISIBLE_DEVICES on the Ollama server before it starts.
    Phase 0 just prints the recommendation; wiring it is a Phase-1 Supervisor job.
    """
    if not gpus or roles["llm"] == roles["voice"]:
        return  # CPU-only or single shared card: nothing to pin.
    print(f"[hint] To pin the LLM to GPU {roles['llm']}, start the Ollama server with "
          f"CUDA_VISIBLE_DEVICES={roles['llm']} (e.g. set it, then `ollama serve`).")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    gpus = detect_gpus()
    roles = assign_roles(gpus)
    print(f"GPUs: {gpus or 'none'}")
    print(f"Roles: {roles}")
    print_llm_pinning(roles, gpus)
    print()

    threading.Thread(target=watch_killswitch, daemon=True).start()

    speak = tts.make_speaker(roles["voice"])
    recorder = stt.make_recorder(roles["voice"])
    with recorder:                       # ensures the recorder shuts down cleanly
        loop.run(recorder, speak)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nbye")
