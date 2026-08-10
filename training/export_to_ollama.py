"""Phase 3 tail — merge adapter -> fp16 -> GGUF Q4_K_M -> Ollama tag -> smoke test.

Reloads the QLoRA adapter from a run dir, merges to fp16, converts to GGUF with the
vendored llama.cpp converter, quantizes to Q4_K_M with the prebuilt llama-quantize,
writes a Modelfile, `ollama create dryrun-<...>`, and runs one smoke prompt, asserting
the reply contains a syntactically valid tool call. Every stage is timed.

CLI:
  python export_to_ollama.py --config configs/dryrun_4b.yaml
  python export_to_ollama.py --config configs/dryrun_4b.yaml --run runs/<ts>
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

import gpu_guard  # pin 5090 before torch
import ollama_util
import yaml

HERE = Path(__file__).resolve().parent
LLAMA_CONVERT = HERE / "vendor" / "llama.cpp" / "convert_hf_to_gguf.py"
LLAMA_QUANT = HERE / "vendor" / "llama-bin" / "llama-quantize.exe"

PERSONA = (
    "You are Jarvis, a concise, dry, helpful voice assistant running locally on the "
    "user's Windows PC. You address the user as \"sir\". You can operate the computer "
    "through real tools. When the user asks you to DO something, respond with a single "
    "tool call; when they are chatting, reply briefly in persona."
)


def latest_run(runs_dir: Path) -> Path:
    runs = [d for d in runs_dir.iterdir()
            if d.is_dir() and (d / "adapter_config.json").exists()]
    if not runs:
        raise FileNotFoundError(f"no adapter runs under {runs_dir}")
    return max(runs, key=lambda d: d.stat().st_mtime)


def validate_tool_call(text: str) -> tuple[bool, str]:
    """A reply is valid if it has a <tool_call> block (or bare JSON) that parses to
    an object with a string 'name' and a dict 'arguments'."""
    candidates = re.findall(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", text, re.S)
    if not candidates:
        candidates = re.findall(r"(\{[^{}]*\"name\"[^{}]*\"arguments\".*?\})", text, re.S)
    for c in candidates:
        try:
            obj = json.loads(c)
        except json.JSONDecodeError:
            continue
        if isinstance(obj.get("name"), str) and isinstance(obj.get("arguments"), dict):
            return True, json.dumps(obj, ensure_ascii=False)
    return False, "no syntactically valid tool call found"


def merge_16bit(run_dir: Path, merged_dir: Path, max_seq_length: int) -> None:
    """Load base+adapter via Unsloth and save a merged fp16 HF model."""
    gpu_guard.select_5090()
    from unsloth import FastLanguageModel
    gpu_guard.assert_torch_on_5090()
    # Reload the 4-bit base + adapter exactly as trained; save_pretrained_merged
    # dequantizes the base and folds in the LoRA deltas to produce a clean fp16 model.
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=str(run_dir),
        max_seq_length=max_seq_length,
        load_in_4bit=True,
        dtype=None,
    )
    model.save_pretrained_merged(str(merged_dir), tokenizer, save_method="merged_16bit")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--run", default=None, help="adapter run dir (default: latest)")
    ap.add_argument("--tag", default=None)
    ap.add_argument("--quant", default=None)
    ap.add_argument("--smoke-prompt", default=None)
    args = ap.parse_args()

    cfg = yaml.safe_load((HERE / args.config).read_text(encoding="utf-8")
                         if not Path(args.config).is_absolute()
                         else Path(args.config).read_text(encoding="utf-8"))
    ecfg = cfg.get("export", {})
    tag = args.tag or ecfg.get("ollama_tag", "dryrun-4b")
    quant = args.quant or ecfg.get("quantization", "Q4_K_M")
    smoke = args.smoke_prompt or ecfg.get("smoke_prompt", "Open Spotify.")
    max_seq = cfg.get("max_seq_length", 2048)

    runs_dir = HERE / cfg.get("runs_dir", "runs")
    run_dir = Path(args.run) if args.run else latest_run(runs_dir)
    if not run_dir.is_absolute():
        run_dir = HERE / run_dir
    print(f"[export] run dir: {run_dir}")

    logs = HERE / "logs"
    logs.mkdir(exist_ok=True)
    timings: dict[str, float] = {}
    gguf_dir = run_dir / "gguf"
    gguf_dir.mkdir(exist_ok=True)
    merged_dir = run_dir / "merged"
    f16 = gguf_dir / "model.f16.gguf"
    quant_path = gguf_dir / f"model.{quant}.gguf"
    modelfile = gguf_dir / "Modelfile"

    import sys

    # Stage 1 — merge to fp16 (skip if already merged; resumable).
    if merged_dir.is_dir() and any(merged_dir.glob("*.safetensors")):
        print(f"[export] merged/ already present, skipping merge")
        timings["merge_s"] = "skipped"
    else:
        free = ollama_util.free_vram()   # free the 5090 before loading the model
        print(f"[export] freed VRAM; stopped: {free['stopped']}")
        t = time.time()
        merge_16bit(run_dir, merged_dir, max_seq)
        timings["merge_s"] = round(time.time() - t, 2)
        print(f"[export] merged -> {merged_dir} ({timings['merge_s']}s)")

    # Stage 2 — convert HF -> GGUF f16 (skip if present).
    if f16.exists() and f16.stat().st_size > 0:
        print(f"[export] {f16.name} already present, skipping convert")
        timings["convert_s"] = "skipped"
    else:
        t = time.time()
        conv = subprocess.run(
            [sys.executable, str(LLAMA_CONVERT), str(merged_dir),
             "--outfile", str(f16), "--outtype", "f16"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        (logs / "convert.log").write_text(
            (conv.stdout or "") + "\n" + (conv.stderr or ""), encoding="utf-8")
        if conv.returncode != 0 or not f16.exists():
            print("[export] convert FAILED; see logs/convert.log")
            return 2
        timings["convert_s"] = round(time.time() - t, 2)
        print(f"[export] gguf f16 -> {f16.name} ({timings['convert_s']}s)")

    # Stage 3 — quantize to Q4_K_M (skip if present).
    if quant_path.exists() and quant_path.stat().st_size > 0:
        print(f"[export] {quant_path.name} already present, skipping quantize")
        timings["quantize_s"] = "skipped"
    else:
        t = time.time()
        q = subprocess.run([str(LLAMA_QUANT), str(f16), str(quant_path), quant],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        (logs / "quantize.log").write_text(
            (q.stdout or "") + "\n" + (q.stderr or ""), encoding="utf-8")
        if q.returncode != 0 or not quant_path.exists():
            print("[export] quantize FAILED; see logs/quantize.log")
            return 3
        timings["quantize_s"] = round(time.time() - t, 2)
    size_gb = quant_path.stat().st_size / (1024**3)
    print(f"[export] quantized -> {quant_path.name} ({size_gb:.2f} GB)")

    # Stage 4 — Modelfile + ollama create (NEW dryrun- tag only).
    num_predict = int(ecfg.get("num_predict", 256))
    num_ctx = int(ecfg.get("num_ctx", 4096))
    # Custom TEMPLATE that reproduces the EXACT no_think training prompt (ends at
    # the assistant marker; the model itself generates the empty think block +
    # tool call). Ollama's default Qwen3 template serves in thinking mode, which
    # does not match how this adapter was trained — verified via raw /api/generate.
    template = ("<|im_start|>system\n{{ .System }}<|im_end|>\n"
                "<|im_start|>user\n{{ .Prompt }}<|im_end|>\n"
                "<|im_start|>assistant\n")
    modelfile.write_text(
        f"FROM ./{quant_path.name}\n"
        f'SYSTEM """{PERSONA}"""\n'
        f'TEMPLATE """{template}"""\n'
        "PARAMETER temperature 0.1\n"
        f"PARAMETER num_predict {num_predict}\n"   # cap runaway generation
        f"PARAMETER num_ctx {num_ctx}\n"
        'PARAMETER stop "<|im_end|>"\n',
        encoding="utf-8")
    t = time.time()
    cr = ollama_util.create(tag, str(modelfile))
    (logs / "ollama_create.log").write_text(
        (cr.stdout or "") + "\n" + (cr.stderr or ""), encoding="utf-8")
    if cr.returncode != 0:
        print("[export] ollama create FAILED; see logs/ollama_create.log")
        return 4
    timings["create_s"] = round(time.time() - t, 2)
    print(f"[export] ollama create {tag} OK ({timings['create_s']}s)")

    # Stage 5 — smoke prompt, assert a valid tool call.
    t = time.time()
    reply = ollama_util.run_prompt(tag, smoke)
    timings["smoke_s"] = round(time.time() - t, 2)
    ok, detail = validate_tool_call(reply)
    (logs / "smoke.log").write_text(
        f"prompt: {smoke}\ntag: {tag}\nvalid_tool_call: {ok}\ndetail: {detail}\n"
        + "=" * 60 + "\n" + reply, encoding="utf-8")
    print(f"[export] smoke reply valid tool call: {ok} ({detail})")

    stats = {"run_dir": str(run_dir), "tag": tag, "quant": quant,
             "gguf": str(quant_path), "gguf_size_gb": round(size_gb, 2),
             "valid_tool_call": ok, "tool_call": detail, "timings": timings}
    (logs / "export_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print("[export] " + json.dumps(stats))
    return 0 if ok else 5


if __name__ == "__main__":
    raise SystemExit(main())
