"""Phase 1 acceptance: verify the training environment on the RTX 5090.

Prints torch version, CUDA version, device name (must contain "5090"), bf16 support,
and runs a 1024x1024 matmul on the GPU. Writes a copy of everything to
training/logs/env_check.txt. Exits non-zero if the 5090 is not the active device.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

# Pin to the 5090 BEFORE importing torch.
import gpu_guard

LOG = Path(__file__).with_name("logs") / "env_check.txt"


def main() -> int:
    buf = io.StringIO()

    def emit(*args):
        line = " ".join(str(a) for a in args)
        print(line)
        buf.write(line + "\n")

    idx, name = gpu_guard.select_5090()
    emit(f"[gpu_guard] pinned CUDA_VISIBLE_DEVICES={idx} -> {name}")

    import torch

    emit(f"torch version      : {torch.__version__}")
    emit(f"torch CUDA build   : {torch.version.cuda}")
    emit(f"cuDNN version      : {torch.backends.cudnn.version()}")
    emit(f"CUDA available     : {torch.cuda.is_available()}")

    active = gpu_guard.assert_torch_on_5090()
    emit(f"active device name : {active}")
    emit(f"'5090' in name     : {'5090' in active}  (hard gate: must be True)")

    cap = torch.cuda.get_device_capability(0)
    emit(f"compute capability : sm_{cap[0]}{cap[1]}  (Blackwell 5090 == sm_120)")
    total_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
    emit(f"total VRAM (GiB)   : {total_gb:.1f}")

    bf16 = torch.cuda.is_bf16_supported()
    emit(f"bf16 supported     : {bf16}")

    # 1024x1024 matmul on the GPU.
    dtype = torch.bfloat16 if bf16 else torch.float16
    a = torch.randn(1024, 1024, device="cuda", dtype=dtype)
    b = torch.randn(1024, 1024, device="cuda", dtype=dtype)
    c = a @ b
    torch.cuda.synchronize()
    emit(
        f"matmul 1024x1024   : OK dtype={dtype} out_shape={tuple(c.shape)} "
        f"checksum={c.float().sum().item():.4f}"
    )
    emit("RESULT: PASS")

    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(buf.getvalue(), encoding="utf-8")
    emit(f"(written to {LOG})")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - surface failure clearly for the report
        Path(LOG).parent.mkdir(parents=True, exist_ok=True)
        Path(LOG).write_text(f"RESULT: FAIL\n{type(exc).__name__}: {exc}\n", encoding="utf-8")
        print(f"RESULT: FAIL\n{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
