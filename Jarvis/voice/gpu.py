"""
Resolve the GPU role map to a device torch can actually use.

nvidia-smi seeing a card is NOT the same as torch being able to use it: a
CPU-only torch build reports `torch.cuda.is_available() == False` even on a box
with a real GPU. So before handing a "cuda" device to the voice models we check
torch, and fall back to CPU (loudly) instead of crashing.

Per-stack device override (so you can flip GPU/CPU from .env without code edits):
  JARVIS_STT_DEVICE = auto | cpu | cuda | <gpu index>
  JARVIS_TTS_DEVICE = auto | cpu | cuda | <gpu index>
  "auto"  -> use the GPU role map (resolve_device's normal behaviour).
  "cpu"   -> force CPU for that stack.
  "cuda"/"<n>" -> force that GPU index.
On a 12 GB card llama3.1:8b (~6 GB) + Whisper small (~1-2 GB) + Kokoro fit
together, so "auto" loads everything on the GPU. Drop STT to cpu if the Whisper
subprocess crashes with BrokenPipeError on your driver/CUDA combo.
"""

import os


def device_override(env_name: str):
    """
    Read a per-stack device override from the environment.
    Returns one of: None (no override / "auto"), "cpu", or an int GPU index.
    """
    raw = os.getenv(env_name, "auto").strip().lower()
    if raw in ("", "auto"):
        return None
    if raw == "cpu":
        return "cpu"
    if raw == "cuda":
        return 0
    try:
        return int(raw)
    except ValueError:
        print(f"[gpu] {env_name}={raw!r} is not a valid device — ignoring (using auto).")
        return None


def resolve_device(role_device, env_override: str | None = None):
    """
    role_device: a GPU index (int) from launcher.assign_roles, or "cpu".
    env_override: name of an env var (e.g. "JARVIS_STT_DEVICE") to consult first;
        its value wins over the role map when set to something other than auto.
    Returns (device_str, index) where device_str is "cuda" or "cpu".
    """
    stack = env_override or "voice"

    if env_override is not None:
        forced = device_override(env_override)
        if forced == "cpu":
            print(f"[gpu] {stack}: CPU (forced via .env)")
            return "cpu", 0
        if isinstance(forced, int):
            role_device = forced            # fall through to the torch check below

    if role_device == "cpu":
        print(f"[gpu] {stack}: CPU (role map)")
        return "cpu", 0
    try:
        import torch
        if torch.cuda.is_available():
            print(f"[gpu] {stack}: CUDA GPU {role_device} "
                  f"({torch.cuda.get_device_name(int(role_device))})")
            return "cuda", int(role_device)
    except Exception:
        pass
    print(f"[gpu] GPU {role_device} is visible to nvidia-smi but torch has no CUDA - "
          f"running the voice stack on CPU (slower). For GPU speed install the CUDA "
          f"build of torch: https://pytorch.org")
    return "cpu", 0
