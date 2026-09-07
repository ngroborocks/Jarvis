"""Phase 3 — config-driven Unsloth QLoRA trainer (5090-only).

Trains a QLoRA adapter on a Qwen3 4-bit base using a rendered, assistant-masked
dataset (see format_traces.py). Checkpoints every N steps to runs/<timestamp>/.
Exposes run() so the Phase-4 daemon can wrap it with pause/resume/ntfy/power-limit.

Hard rule: this module pins CUDA to the RTX 5090 (gpu_guard) before importing torch
and refuses to run on anything else.

CLI:
  python train_qlora.py --config configs/dryrun_4b.yaml
  python train_qlora.py --config configs/dryrun_4b.yaml --resume auto
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import gpu_guard  # MUST precede torch; pins CUDA_VISIBLE_DEVICES to the 5090
import yaml

HERE = Path(__file__).resolve().parent


# --- Config ------------------------------------------------------------------

@dataclass
class Config:
    raw: dict
    path: Path

    def __getitem__(self, k):  # convenience passthrough
        return self.raw[k]

    def get(self, k, default=None):
        return self.raw.get(k, default)


def load_config(path: str) -> Config:
    p = Path(path)
    if not p.is_absolute():
        p = HERE / p
    with open(p, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return Config(raw=raw, path=p)


def _resolve(path_like: str) -> Path:
    p = Path(path_like)
    return p if p.is_absolute() else HERE / p


def latest_run_with_checkpoint(runs_dir: Path) -> Path | None:
    """Newest runs/<ts>/ containing a checkpoint-* subdir (for --resume auto)."""
    if not runs_dir.is_dir():
        return None
    candidates = []
    for d in runs_dir.iterdir():
        if d.is_dir() and any(c.name.startswith("checkpoint-") for c in d.iterdir()):
            candidates.append(d)
    if not candidates:
        return None
    return max(candidates, key=lambda d: d.stat().st_mtime)


# --- Training ----------------------------------------------------------------

@dataclass
class RunStats:
    run_dir: str = ""
    resumed: bool = False
    train_runtime_s: float = 0.0
    train_steps: int = 0
    tokens_per_sec: float = 0.0
    peak_vram_gib: float = 0.0
    final_loss: float | None = None
    stopped_for_pause: bool = False
    extra: dict = field(default_factory=dict)


def run(cfg: Config, *, resume: str | None = None,
        extra_callbacks: list | None = None) -> RunStats:
    """Train one QLoRA run. resume: None | 'auto' | explicit run-dir path."""
    idx, name = gpu_guard.select_5090()
    print(f"[train] GPU pinned: CUDA_VISIBLE_DEVICES={idx} -> {name}")

    # Free the 5090 before training: unload any resident Ollama model (does NOT
    # delete anything on disk). Phase 3 requirement.
    import ollama_util
    print("[train] ollama ps before free:\n" + ollama_util.ps())
    freed = ollama_util.free_vram()
    print(f"[train] unloaded resident models: {freed['stopped']}")

    from unsloth import FastLanguageModel          # imports torch under the hood
    from unsloth.chat_templates import train_on_responses_only
    import torch
    from datasets import load_dataset
    from trl import SFTConfig, SFTTrainer

    gpu_guard.assert_torch_on_5090()
    torch.cuda.reset_peak_memory_stats()

    tcfg = cfg["train"]
    runs_dir = _resolve(cfg.get("runs_dir", "runs"))
    runs_dir.mkdir(parents=True, exist_ok=True)

    # Resolve the run/output directory (fresh timestamp or resume target).
    resume_dir: Path | None = None
    if resume == "auto":
        resume_dir = latest_run_with_checkpoint(runs_dir)
    elif resume:
        resume_dir = _resolve(resume)
    if resume_dir is not None:
        run_dir = resume_dir
        print(f"[train] RESUMING in {run_dir}")
    else:
        run_dir = runs_dir / datetime.now().strftime("%Y%m%d-%H%M%S")
        run_dir.mkdir(parents=True, exist_ok=True)
        print(f"[train] fresh run: {run_dir}")

    # Model + LoRA.
    _fp_kwargs = {}
    if cfg.get("use_exact_model_name"):
        # load the pre-quantized 4-bit repo AS-IS (skip Unsloth's fp16+dynamic-quant
        # remap) — required on RAM-limited machines that can't materialise the fp16 base
        _fp_kwargs["use_exact_model_name"] = True
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=cfg["model"],
        max_seq_length=cfg["max_seq_length"],
        load_in_4bit=cfg.get("load_in_4bit", True),
        dtype=None,                                  # auto: bf16 on Blackwell
        **_fp_kwargs,
    )
    lcfg = cfg["lora"]
    model = FastLanguageModel.get_peft_model(
        model,
        r=lcfg["r"],
        lora_alpha=lcfg["alpha"],
        lora_dropout=lcfg.get("dropout", 0.0),
        target_modules=lcfg["target_modules"],
        bias="none",
        use_gradient_checkpointing=(
            "unsloth" if tcfg.get("gradient_checkpointing", True) else False),
        random_state=tcfg.get("seed", 3407),
    )

    # Optional: initialise the fresh LoRA from a banked adapter so a SHORT run
    # continues training an existing brain (v5.1 targeted retrain, 2026-09-07)
    # instead of starting a new adapter from random init. Same recipe required
    # (r/alpha/targets); every tensor must map or we abort — an unattended run
    # must never silently train a random-init adapter under a "retrain" name.
    init_adapter = cfg.get("init_adapter")
    if init_adapter and resume_dir is None:
        from safetensors.torch import load_file
        from peft import set_peft_model_state_dict
        ap = _resolve(init_adapter)
        ap = ap / "adapter_model.safetensors" if ap.is_dir() else ap
        sd = load_file(str(ap))
        res = set_peft_model_state_dict(model, sd)
        unexpected = list(getattr(res, "unexpected_keys", []) or [])
        n_model = sum(1 for k, _ in model.named_parameters() if "lora_" in k)
        if unexpected or len(sd) != n_model:
            raise RuntimeError(
                f"init_adapter key mismatch: file has {len(sd)} tensors, model has "
                f"{n_model} lora params, unexpected={unexpected[:5]}")
        print(f"[train] LoRA initialised from {ap} ({len(sd)} tensors matched)")

    # Dataset — already rendered to a `text` field with the no_think template.
    ds_path = _resolve(cfg["dataset"])
    if not ds_path.is_file():
        raise FileNotFoundError(
            f"dataset {ds_path} missing — run format_traces.py first")
    dataset = load_dataset("json", data_files=str(ds_path), split="train")
    text_field = cfg.get("text_field", "text")
    print(f"[train] dataset: {ds_path.name} ({len(dataset)} examples)")

    bf16 = torch.cuda.is_bf16_supported()
    sft_args = SFTConfig(
        output_dir=str(run_dir),
        dataset_text_field=text_field,
        max_length=cfg["max_seq_length"],           # TRL 0.24 renamed max_seq_length
        packing=False,                               # keep 1 example per row for masking
        per_device_train_batch_size=tcfg.get("per_device_train_batch_size", 2),
        gradient_accumulation_steps=tcfg.get("gradient_accumulation_steps", 4),
        num_train_epochs=tcfg.get("num_train_epochs", 1),
        max_steps=tcfg.get("max_steps", -1),
        learning_rate=float(tcfg.get("learning_rate", 2e-4)),
        warmup_steps=tcfg.get("warmup_steps", 5),
        logging_steps=tcfg.get("logging_steps", 1),
        save_steps=tcfg.get("save_steps", 20),
        save_strategy="steps",
        # Rotate old checkpoints. Without this the config's save_total_limit was
        # silently ignored and checkpoints accumulated (7.2GB each on the 30B),
        # filling the disk mid-serialize and leaving a weightless stub dir that
        # then broke `--resume auto`. Default 2 = last + previous.
        save_total_limit=tcfg.get("save_total_limit", 2),
        optim=tcfg.get("optim", "adamw_8bit"),
        lr_scheduler_type=tcfg.get("lr_scheduler_type", "linear"),
        weight_decay=float(tcfg.get("weight_decay", 0.01)),
        seed=tcfg.get("seed", 3407),
        bf16=bf16,
        fp16=not bf16,
        report_to="none",
    )
    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,                  # TRL 0.24 renamed tokenizer
        train_dataset=dataset,
        args=sft_args,
    )

    # Assistant-tokens-only loss masking (Phase 2 requirement, wired here).
    mcfg = cfg["masking"]
    trainer = train_on_responses_only(
        trainer,
        instruction_part=mcfg["instruction_part"],
        response_part=mcfg["response_part"],
    )

    for cb in (extra_callbacks or []):
        trainer.add_callback(cb)

    # Train. When resuming, output_dir == resume_dir, so True makes the Trainer
    # pick up the last checkpoint-* inside it.
    t0 = time.time()
    train_out = trainer.train(
        resume_from_checkpoint=True if resume_dir is not None else None)
    runtime = time.time() - t0

    # Always leave a final adapter checkpoint on disk.
    trainer.save_model(str(run_dir))
    tokenizer.save_pretrained(str(run_dir))

    peak = torch.cuda.max_memory_reserved() / (1024**3)
    metrics = getattr(train_out, "metrics", {}) or {}
    steps = int(metrics.get("global_step", trainer.state.global_step) or 0)
    # tokens/sec from the masked dataset token totals.
    try:
        total_tokens = sum(
            len(tokenizer(ex[text_field])["input_ids"]) for ex in dataset)
        epochs = float(metrics.get("epoch", tcfg.get("num_train_epochs", 1)) or 1)
        tps = (total_tokens * epochs) / runtime if runtime > 0 else 0.0
    except Exception:
        tps = 0.0

    stats = RunStats(
        run_dir=str(run_dir),
        resumed=resume_dir is not None,
        train_runtime_s=round(runtime, 2),
        train_steps=steps,
        tokens_per_sec=round(tps, 1),
        peak_vram_gib=round(peak, 2),
        final_loss=metrics.get("train_loss"),
        stopped_for_pause=any(
            getattr(cb, "paused", False) for cb in (extra_callbacks or [])),
        extra={"metrics": metrics, "gpu": name},
    )
    # Persist a small stats file next to the checkpoints.
    (run_dir / "train_stats.json").write_text(
        json.dumps(stats.__dict__, indent=2, default=str), encoding="utf-8")
    print(f"[train] done: {stats.train_steps} steps, {stats.train_runtime_s}s, "
          f"peak {stats.peak_vram_gib} GiB, {stats.tokens_per_sec} tok/s")
    return stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--resume", default=None,
                    help="'auto' (latest checkpoint) or an explicit run dir")
    args = ap.parse_args()
    cfg = load_config(args.config)
    stats = run(cfg, resume=args.resume)
    print(json.dumps(stats.__dict__, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
