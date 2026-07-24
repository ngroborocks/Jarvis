"""Merge the trained QLoRA adapter into the fp16 base and save a full model.

Uses Unsloth's `save_pretrained_merged(..., save_method="merged_16bit")`.
This is deliberate and NOT interchangeable with a plain PEFT merge or
`convert_lora_to_gguf.py`: neither of those can map Unsloth's fused MoE expert
LoRA (`mlp.experts.*`), and silently dropping the 192 expert tensors is exactly
how the v2 export was corrupted (see training/MERGE_V3_RUNBOOK.md).

Requires a big box: the fp16 Qwen3-30B-A3B base (~61 GB) is materialized during
the merge, which is why this never ran on the 5090 host (31 GB RAM).

CLI:
  python merge_adapter.py --adapter runs/30b-general --out merged_fp16_30b_v4
"""
from __future__ import annotations

import argparse
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _resolve(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else HERE / q


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", required=True, help="trained adapter dir")
    ap.add_argument("--out", required=True, help="output dir for the merged fp16 model")
    ap.add_argument("--max-seq-length", type=int, default=4096)
    ap.add_argument("--base", default=None,
                    help="override base repo (default: read from adapter_config.json)")
    args = ap.parse_args()

    adapter = _resolve(args.adapter)
    out = _resolve(args.out)
    if not (adapter / "adapter_model.safetensors").is_file():
        raise FileNotFoundError(f"no adapter_model.safetensors in {adapter}")

    if args.base:
        # Point the adapter at a different base by rewriting a COPY of the dir's
        # adapter_config.json (the original adapter is never modified).
        import json
        import shutil

        patched = adapter.parent / (adapter.name + "_rebased")
        if patched.exists():
            shutil.rmtree(patched)
        shutil.copytree(adapter, patched,
                        ignore=shutil.ignore_patterns("checkpoint-*"))
        cfg_path = patched / "adapter_config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["base_model_name_or_path"] = args.base
        cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        adapter = patched
        print(f"[merge] base overridden -> {args.base} (using copy {patched})")

    from unsloth import FastLanguageModel

    # load_in_4bit=False -> fp16 base is materialized; this is the RAM-hungry step.
    # Passing the ADAPTER dir means Unsloth resolves the base from
    # adapter_config.json and attaches the LoRA (incl. the fused MoE experts).
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=str(adapter),
        max_seq_length=args.max_seq_length,
        dtype=None,
        load_in_4bit=False,
    )
    print(f"[merge] loaded fp16 base + adapter from {adapter}")
    model.save_pretrained_merged(str(out), tokenizer, save_method="merged_16bit")
    print(f"[merge] merged model written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
