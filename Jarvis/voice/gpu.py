"""
Resolve the GPU role map to a device torch can actually use.

nvidia-smi seeing a card is NOT the same as torch being able to use it: a
CPU-only torch build reports `torch.cuda.is_available() == False` even on a box
with a real GPU. So before handing a "cuda" device to the voice models we check
torch, and fall back to CPU (loudly) instead of crashing.
"""


def resolve_device(role_device):
    """
    role_device: a GPU index (int) from launcher.assign_roles, or "cpu".
    Returns (device_str, index) where device_str is "cuda" or "cpu".
    """
    if role_device == "cpu":
        return "cpu", 0
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda", int(role_device)
    except Exception:
        pass
    print(f"[gpu] GPU {role_device} is visible to nvidia-smi but torch has no CUDA - "
          f"running the voice stack on CPU (slower). For GPU speed install the CUDA "
          f"build of torch: https://pytorch.org")
    return "cpu", 0
