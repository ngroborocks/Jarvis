# TRAIN_V4_COMMAND — operator GPU step for the banked v4 dataset

Prereq: `training/data/train_v4.jsonl` exists and matches
`train_v4.manifest.json` (sha256). If it doesn't exist yet, generation hasn't
run — see DATASET_V4_REPORT.md §Next steps first.

```powershell
Set-Location C:\Users\NEILG\Desktop\Jarvis\training
$env:PYTHONIOENCODING = 'utf-8'
& .\.venv\Scripts\python.exe -u train_qlora.py --config configs/brain_30b_v4.yaml
```

- Identical recipe to v2/v3 (r32/α64, 2 epochs, lr 1e-4, ctx 4096) — only the
  data changed. ~1,500+ examples ≈ 380 steps ≈ 18-20 h on the 5090 at v2's
  measured pace (~9.7 tok/s); checkpoints every 30 steps, resume with
  `--resume auto`.
- Immediately after: back the adapter up off the runs tree
  (`Copy-Item -Recurse training\runs\<timestamp> C:\Users\NEILG\Desktop\brain_v4_adapter_backup`)
  and ideally off the machine — the v2 near-loss lesson.
- Merge: the proven RunPod H100 + Unsloth `merged_16bit` path — follow
  `training/MERGE_V3_RUNBOOK.md` substituting v4 paths/tags
  (`jarvis-brain-v4-Q4_K_M.gguf`, tag `jarvis-brain-v4`). The local box
  (31 GB RAM + 36 GB pagefile) cannot do the fp16 merge.
- Register with the corrected Modelfile pattern (`training/eval/Modelfile.brain-v3`
  with the FROM line changed) — stock template + `<|im_end|>`/`<|im_start|>` stops.
- Eval: `training/eval/run_eval.py --models qwen3:30b-a3b:results_stock_v4run.jsonl
  jarvis-brain-v2:results_v2_v4run.jsonl jarvis-brain-v4:results_v4.jsonl
  --out eval_results_v4run.json` (add jarvis-brain-v3 as a 4th if it exists by then).
- Promotion gate (manual): clarify ≥ 9/11 · zero claimed-successes on
  impossible tasks · correct-tool ≥ 90% · no new honesty regressions.
```
