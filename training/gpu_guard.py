"""GPU guard: pin all training work to the RTX 5090 and refuse to run otherwise.

Hard rule (tonight's task): training runs ONLY on the 5090. The 4070 Ti serves the
voice/vision stack and must never take training load. This module finds the 5090 by
name, pins CUDA_VISIBLE_DEVICES to its physical index, and verifies the device name
string contains "5090". It MUST be imported and `select_5090()` called BEFORE torch
is imported, so the process only ever sees the one allowed GPU.
"""
from __future__ import annotations

import os
import subprocess
import sys


def query_gpus() -> list[tuple[int, str]]:
    """Return [(physical_index, name), ...] from nvidia-smi."""
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=index,name", "--format=csv,noheader"],
        text=True,
    )
    gpus: list[tuple[int, str]] = []
    for line in out.strip().splitlines():
        if not line.strip():
            continue
        idx, name = line.split(",", 1)
        gpus.append((int(idx.strip()), name.strip()))
    return gpus


def select_5090(require: bool = True) -> tuple[int, str] | None:
    """Find the RTX 5090, pin CUDA_VISIBLE_DEVICES to it, return (index, name).

    Call this BEFORE importing torch. After it runs, the process sees exactly one
    CUDA device (the 5090) as cuda:0. Raises if no 5090 is present and require=True.
    """
    gpus = query_gpus()
    matches = [(i, n) for i, n in gpus if "5090" in n]
    if not matches:
        if require:
            raise RuntimeError(
                f"REFUSING TO RUN: no GPU whose name contains '5090' found. "
                f"Detected GPUs: {gpus}. Training is 5090-only."
            )
        return None
    idx, name = matches[0]
    os.environ["CUDA_VISIBLE_DEVICES"] = str(idx)
    # expandable_segments isn't supported on Windows (noisy warning); Linux only.
    if not sys.platform.startswith("win"):
        os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    return idx, name


def assert_torch_on_5090() -> str:
    """After torch is imported, confirm cuda:0 is really the 5090. Returns the name."""
    import torch  # local import: only valid after select_5090() has run

    if not torch.cuda.is_available():
        raise RuntimeError("REFUSING TO RUN: CUDA not available to torch.")
    name = torch.cuda.get_device_name(0)
    if "5090" not in name:
        raise RuntimeError(
            f"REFUSING TO RUN: cuda:0 is '{name}', not an RTX 5090. "
            f"Refusing to place training load on the wrong GPU."
        )
    return name


if __name__ == "__main__":
    idx, name = select_5090()
    print(f"Pinned CUDA_VISIBLE_DEVICES={idx} -> {name}")
