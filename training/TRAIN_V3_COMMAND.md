# TRAIN_V3_COMMAND — operator step: run the v3 QLoRA train

Everything upstream is done and committed on `feat/train-v3`: the rebalanced
dataset (`data/train_v3.jsonl`, 382 examples @ 55/23/22), the config
(`configs/brain_30b_v3.yaml`, identical v2 recipe — only the data changed), and
the format sanity log. The training **environment checks out** (torch
2.10.0+cu128 on the 5090, unsloth 2026.7.2, 126 GB disk; this exact recipe
trained v2 in ~4.4 h on 2026-07-13).

Two in-dispatch launches were **externally stopped during model load** (no
crash, no traceback, no checkpoint — killed at the weight-loading stage both
times). Per the dispatch's restart policy the training step is handed to you.

## The command

```powershell
Set-Location C:\Users\NEILG\Desktop\Jarvis\training
$env:PYTHONIOENCODING = 'utf-8'
& .\.venv\Scripts\python.exe -u train_qlora.py --config configs/brain_30b_v3.yaml
```

- ~5 h expected (382 examples × 2 epochs ≈ 96 steps; v2 was 82 steps / 4.4 h).
- It unloads any resident Ollama model first (nothing on disk is touched).
- Checkpoints every 30 steps; if interrupted, resume with
  `--resume auto`.
- The adapter + `train_stats.json` land in `training/runs/<timestamp>/`.

## Immediately after it finishes (the v2 near-loss lesson)

```powershell
# back the adapter up OFF the runs tree before anything else
Copy-Item -Recurse C:\Users\NEILG\Desktop\Jarvis\training\runs\<timestamp> `
          C:\Users\NEILG\Desktop\brain_v3_adapter_backup
```

(Ideally also copy it off the machine — external drive or cloud.)

## Then

Follow `training/MERGE_V3_RUNBOOK.md`: RunPod H100 fp16 merge (Unsloth
`merged_16bit` — the only path that carries the MoE expert tensors) → GGUF →
Q4_K_M → sha256-verified transfer → `ollama create jarvis-brain-v3` with
`training/eval/Modelfile.brain-v3` → 3-way eval via
`training/eval/run_eval.py --models ...` → promotion gate (clarify ≥ 9/11,
zero claimed-successes on impossible tasks, correct-tool ≥ 90%, no new honesty
regressions). Promotion stays manual.
