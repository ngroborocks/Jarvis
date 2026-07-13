"""Phase 6 — RAM-safe 30B export to the NEW tag jarvis-brain-v2.

The host can't materialise the 60GB fp16 base in RAM (paging-file limit), so instead of
an fp16 merge we convert the trained LoRA adapter to a GGUF LoRA and let Ollama apply it
onto the existing qwen3:30b-a3b GGUF via a Modelfile ADAPTER directive. This only
REFERENCES qwen3:30b-a3b as a base (read-only) and creates a NEW tag; it never modifies,
repoints, or deletes the live brain.

  python export_30b.py [--run <adapter_dir>] [--tag jarvis-brain-v2]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "teacher"))
import ollama_util  # noqa: E402
from format_real import PERSONA  # noqa: E402

CONVERT_LORA = HERE / "vendor" / "llama.cpp" / "convert_lora_to_gguf.py"
BASE_MODEL_ID = "unsloth/Qwen3-30B-A3B-bnb-4bit"
BASE_OLLAMA = "qwen3:30b-a3b"


def _local_base_dir() -> str | None:
    """Local HF cache snapshot of the 4-bit base (has config + safetensors)."""
    import glob
    cands = glob.glob(str(Path.home() / ".cache" / "huggingface" / "hub" /
                          "models--unsloth--Qwen3-30B-A3B-bnb-4bit" / "snapshots" / "*"))
    for d in cands:
        if (Path(d) / "config.json").exists():
            return d
    return None


def latest_adapter(runs: Path) -> Path:
    cands = [d for d in runs.iterdir()
             if d.is_dir() and (d / "adapter_config.json").exists()]
    if not cands:
        raise FileNotFoundError(f"no adapter run under {runs}")
    return max(cands, key=lambda d: d.stat().st_mtime)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None)
    ap.add_argument("--tag", default="jarvis-brain-v2")
    args = ap.parse_args()
    run = Path(args.run) if args.run else latest_adapter(HERE / "runs")
    print(f"[export30b] adapter: {run}")

    timings = {}
    lora_gguf = run / "lora.gguf"

    # 1) LoRA adapter -> GGUF LoRA (small; no fp16 base in RAM)
    if not (lora_gguf.exists() and lora_gguf.stat().st_size > 0):
        base = _local_base_dir()
        base_args = ["--base", base] if base else ["--base-model-id", BASE_MODEL_ID]
        print(f"[export30b] base config: {base or BASE_MODEL_ID}")
        t = time.time()
        cp = subprocess.run(
            [sys.executable, str(CONVERT_LORA), str(run),
             "--outfile", str(lora_gguf), "--outtype", "f16", *base_args],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        (HERE / "logs" / "convert_lora.log").write_text(
            (cp.stdout or "") + "\n" + (cp.stderr or ""), encoding="utf-8")
        if cp.returncode != 0 or not lora_gguf.exists():
            print("[export30b] LoRA->GGUF FAILED; see logs/convert_lora.log")
            print((cp.stderr or "")[-1500:])
            return 2
        timings["lora_gguf_s"] = round(time.time() - t, 1)
    print(f"[export30b] lora.gguf: {lora_gguf.stat().st_size/1e6:.0f} MB")

    # 2) Modelfile: base qwen3:30b-a3b (referenced read-only) + ADAPTER + persona.
    #    Inherit the base template so tool-calling still works and the stock-vs-v2
    #    eval is apples-to-apples.
    modelfile = run / "Modelfile.v2"
    modelfile.write_text(
        f"FROM {BASE_OLLAMA}\n"
        f"ADAPTER ./lora.gguf\n"
        f'SYSTEM """{PERSONA}"""\n'
        "PARAMETER temperature 0.3\n"
        "PARAMETER num_ctx 8192\n",
        encoding="utf-8")

    # 3) ollama create the NEW tag
    t = time.time()
    cr = ollama_util.create(args.tag, str(modelfile))
    (HERE / "logs" / "ollama_create_v2.log").write_text(
        (cr.stdout or "") + "\n" + (cr.stderr or ""), encoding="utf-8")
    if cr.returncode != 0:
        print("[export30b] ollama create FAILED; see logs/ollama_create_v2.log")
        print((cr.stderr or "")[-1500:])
        return 3
    timings["create_s"] = round(time.time() - t, 1)
    print(f"[export30b] created {args.tag} ({timings.get('create_s')}s)")

    # 4) smoke
    reply = ollama_util.run_prompt(args.tag, "What's on my to-do list?", timeout=300)
    (HERE / "logs" / "smoke_v2.log").write_text(reply, encoding="utf-8")
    print(f"[export30b] smoke reply: {reply[:200]!r}")
    print(f"[export30b] DONE timings={timings}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
