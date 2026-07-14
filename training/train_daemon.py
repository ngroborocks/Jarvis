"""Phase 4 — pausable, resumable training daemon wrapping train_qlora.

Responsibilities layered on top of train_qlora.run():
  * Checkpoint every N steps (save_steps from the config).
  * PAUSE sentinel: if training/PAUSE appears mid-run, save a checkpoint, write a
    state file, and exit 0. `--resume` (auto) continues from the latest checkpoint.
  * ntfy notifications on start, each checkpoint, completion, and failure.
  * --power-limit <watts>: apply `nvidia-smi -pl` on the 5090 before the run and
    restore the default afterwards, including on crash (try/finally).

This daemon is unrelated to the Jarvis supervisor.py and never imports it.

CLI:
  python train_daemon.py --config configs/dryrun_4b.yaml [--power-limit 400]
  python train_daemon.py --config configs/dryrun_4b.yaml --resume auto
"""
from __future__ import annotations

import gpu_guard  # pin the 5090 BEFORE torch/transformers get imported anywhere
_IDX, _NAME = gpu_guard.select_5090()

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import notify
import train_qlora
from transformers import TrainerCallback

HERE = Path(__file__).resolve().parent


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else HERE / q


# --- nvidia-smi power limit (5090 only, restore in finally) -------------------

def _query_power_limits() -> tuple[float, float, float]:
    out = subprocess.check_output(
        ["nvidia-smi", "-i", str(_IDX),
         "--query-gpu=power.default_limit,power.max_limit,power.min_limit",
         "--format=csv,noheader,nounits"], text=True)
    d, mx, mn = (float(x.strip()) for x in out.strip().split(","))
    return d, mx, mn


class PowerLimit:
    """Context manager: set the 5090 power limit, always restore the default."""

    def __init__(self, watts: int | None):
        self.watts = watts
        self.applied = False
        self.default: float | None = None

    def __enter__(self):
        if self.watts is None:
            return self
        try:
            self.default, mx, mn = _query_power_limits()
            w = int(max(min(self.watts, mx), mn))     # clamp to allowed range
            r = subprocess.run(["nvidia-smi", "-i", str(_IDX), "-pl", str(w)],
                               capture_output=True, text=True)
            if r.returncode == 0:
                self.applied = True
                print(f"[daemon] power limit -> {w}W (default {self.default}W)")
            else:
                print("[daemon] power-limit set failed (admin required?): "
                      f"{(r.stderr or r.stdout).strip()}")
        except Exception as e:  # noqa: BLE001
            print(f"[daemon] power-limit error (ignored): {e}")
        return self

    def __exit__(self, *exc):
        if self.applied and self.default is not None:
            try:
                subprocess.run(
                    ["nvidia-smi", "-i", str(_IDX), "-pl", str(int(self.default))],
                    capture_output=True, text=True)
                print(f"[daemon] power limit restored -> {int(self.default)}W")
            except Exception as e:  # noqa: BLE001
                print(f"[daemon] power-limit restore error: {e}")
        return False  # never suppress exceptions


# --- Trainer callbacks -------------------------------------------------------

class PauseCallback(TrainerCallback):
    """Watch the PAUSE sentinel; on appearance, save a checkpoint and stop."""

    def __init__(self, sentinel: Path):
        self.sentinel = sentinel
        self.paused = False

    def on_step_end(self, args, state, control, **kwargs):
        if self.sentinel.exists():
            self.paused = True
            control.should_save = True
            control.should_training_stop = True
            print(f"[daemon] PAUSE sentinel seen at step {state.global_step} "
                  "-> saving checkpoint + stopping")
        return control


class NotifyCallback(TrainerCallback):
    """ntfy on every checkpoint save."""

    def __init__(self):
        self.count = 0

    def on_save(self, args, state, control, **kwargs):
        self.count += 1
        notify.send("Jarvis training",
                    f"checkpoint #{self.count} @ step {state.global_step}",
                    tags="floppy_disk")
        return control


# --- Daemon ------------------------------------------------------------------

def write_state(state_file: Path, **fields) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    fields["timestamp"] = _now()
    state_file.write_text(json.dumps(fields, indent=2, default=str), encoding="utf-8")
    print(f"[daemon] state -> {state_file}: {fields.get('status')}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--resume", default=None, help="'auto' or an explicit run dir")
    ap.add_argument("--power-limit", type=int, default=None,
                    help="watts; applied to the 5090, default restored after")
    args = ap.parse_args()

    cfg = train_qlora.load_config(args.config)
    runs_dir = _resolve(cfg.get("runs_dir", "runs"))
    sentinel = _resolve(cfg.get("pause_sentinel", "PAUSE"))
    state_file = runs_dir / "daemon_state.json"

    # Consume any stale sentinel so a resumed run isn't stopped on its first step.
    if sentinel.exists():
        sentinel.unlink()
        print(f"[daemon] cleared stale sentinel {sentinel}")

    print(f"[daemon] GPU {_IDX} -> {_NAME}; config={args.config}; "
          f"resume={args.resume}; power_limit={args.power_limit}")
    notify.send("Jarvis training",
                f"START ({'resume' if args.resume else 'fresh'}) on {_NAME}",
                tags="rocket")

    pause_cb = PauseCallback(sentinel)
    try:
        with PowerLimit(args.power_limit):
            stats = train_qlora.run(
                cfg, resume=args.resume,
                extra_callbacks=[pause_cb, NotifyCallback()])
    except Exception as e:  # noqa: BLE001
        notify.send("Jarvis training", f"FAILED: {type(e).__name__}: {e}",
                    priority="high", tags="rotating_light")
        write_state(state_file, status="failed", error=f"{type(e).__name__}: {e}",
                    resume=args.resume)
        raise

    if pause_cb.paused:
        write_state(state_file, status="paused", run_dir=stats.run_dir,
                    global_step=stats.train_steps, resume_hint="--resume auto")
        notify.send("Jarvis training",
                    f"PAUSED @ step {stats.train_steps}; checkpoint saved. "
                    "Resume with --resume auto.", tags="double_vertical_bar")
        return 0

    write_state(state_file, status="completed", run_dir=stats.run_dir,
                global_step=stats.train_steps,
                runtime_s=stats.train_runtime_s,
                peak_vram_gib=stats.peak_vram_gib,
                tokens_per_sec=stats.tokens_per_sec)
    notify.send("Jarvis training",
                f"COMPLETE @ step {stats.train_steps} in {stats.train_runtime_s}s "
                f"(peak {stats.peak_vram_gib} GiB, {stats.tokens_per_sec} tok/s)",
                tags="white_check_mark")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
