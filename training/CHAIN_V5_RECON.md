# CHAIN_V5_RECON.md — Phase 0 recon of the v4 training infrastructure

Verified by reading the real files and the real completed-run state, not
assumed. Everything below is what the v5 chain has to plug into.

## What exists and works (reused unchanged)

| Component | Path (main repo) | Notes |
|---|---|---|
| Queue runner | `training/run_train_queue.py` | `--queue <yaml>` (default `configs/queue_v4.yaml`), `--dry-run`, `--cooldown-min`. Per-job subprocess, `queue_state.json`, single-instance lock at `runs_queue/queue.lock`, adapter backup + manifest + sha256 after each job, ntfy at start/job/complete. |
| Daemon | `training/train_daemon.py` | `--config`, `--resume auto`, `--power-limit`. Checkpoints on `save_steps`, PAUSE sentinel polled in `on_step_end`. |
| Trainer | `training/train_qlora.py` | `save_total_limit` fix present in the job configs (`save_total_limit: 2`). |
| Disk guard | `training/disk_guard.py` | Polls C: free; trips the same `training/PAUSE` sentinel. Floor 20 GB default. |
| Pause / resume | `training/pause_training.py`, `resume_training.py` | Sentinel + queue-state hold + disk-guard stop; resume clears both and relaunches detached. |
| Desktop switches | `Desktop\PAUSE-TRAINING.bat`, `RESUME-TRAINING.bat` | Write/delete the sentinel from `cmd` FIRST (so it works even if the venv is broken), then call the python switch. Good pattern — the v5 switches copy it. |
| Detached launch | Task Scheduler `JarvisTrainQueueV4` -> `training/scripts/run_queue_launcher.cmd` | Task **exists and is Ready**. Survives terminal close / logout / reboot. |
| Venv | `training/.venv/Scripts/python.exe` | Present. |
| Adapter bank | `C:\Users\NEILG\Desktop\jarvis_adapter_bank\<job>\` | Manifest + sha256 per job, confirmed populated by v4. |

## Proven recipe (copied verbatim into the v5 job configs)

`r32 / alpha64 / dropout 0.0`, all 7 target modules, `max_seq_length 4096`,
`load_in_4bit`, 2 epochs, `per_device_train_batch_size 1`,
`gradient_accumulation_steps 8`, `lr 1.0e-4`, `warmup_steps 20`,
`save_steps 25`, `save_total_limit 2`, `gradient_checkpointing`,
`adamw_8bit`, linear schedule, `weight_decay 0.01`, `seed 3407`, masking on
`<|im_start|>user\n` / `<|im_start|>assistant\n`. **Not changed.**

---

# DRIFT from the v4 assumptions — four items, all consequential

## 1. The repo is a git WORKTREE split (the big one)

```
C:\Users\NEILG\Desktop\Jarvis                 branch feat/screen-locate   <- venv + queue infra
C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data  branch feat/v5-train-chain  <- v5 data pipeline
```

The v5 dataset is generated and banked **in the worktree**
(`jarvis-v5-data\training\data\`), but the venv, the queue runner, the job
configs and `queue_state.json` all live in the **main** repo
(`Jarvis\training\`). v4 had no such split — everything was one tree.

Consequences the chain must handle:
- **Staging is mandatory, not cosmetic.** The queue resolves `dataset:` paths
  relative to the main repo, so the gate has to copy
  `jarvis-v5-data\training\data\train_v5_*.jsonl` into
  `Jarvis\training\data\` and re-verify sha256 **after** the copy.
- The chain script lives in the worktree (so it commits to this branch) but
  drives the main repo by absolute path.
- `training/PAUSE` means the **main repo's** sentinel for training, and
  `jarvis-v5-data/training/teacher/PAUSE` is the **generation** sentinel.
  They are different files. The v5 pause switch has to handle both.

## 2. `est_min_per_step` in `queue_v4.yaml` is stale by ~5x and ~15x

The yaml carries `3.2` min/step for the 30B and `0.6` for the 8Bs, labelled
"measured on the v2 30B run". The **actual v4 numbers**, from
`jarvis_adapter_bank/30b-general/manifest.json` and the domain-B daemon log:

| job | steps | wall | measured |
|---|---|---|---|
| 30b-general | 1082 | 40,197.7 s (11.2 h) | **37.2 s/step** = 0.62 min/step |
| 8b-domainB | 434 | 1,021.8 s (17.0 min) | **2.35 s/step** = 0.039 min/step |

So the v4 ETA notifications were over-estimating by ~5x (30B) and ~15x (8B).
These constants feed only the ntfy ETA text, never the recipe — but an ETA
that is 5x wrong is worse than none on an unattended multi-day run, so
`queue_v5.yaml` uses the measured values.

## 3. The Task Scheduler task is hard-bound to the v4 queue

`run_queue_launcher.cmd` calls `run_train_queue.py` with **no `--queue`
argument**, so `JarvisTrainQueueV4` would run `configs/queue_v4.yaml` and
retrain v4. The v5 chain therefore needs its own launcher .cmd (passing
`--queue configs/queue_v5.yaml`) plus its own task; registering a task needs
elevation, so the chain attempts `schtasks /Create` and falls back to a
detached `CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS` spawn, logging which
path it took.

## 4. Step-count formula (confirmed, used for all v5 estimates)

`steps = ceil(n_examples * 2 epochs / (1 batch * 8 grad_accum)) = n / 4`

Checks out against every v4 job: 4324→1082, 1733→434, 1508→378, 1083→272.

# Honest v5 duration estimates

`train_v5_big.jsonl` = v4 folded forward (4,324) + ~9,000 new v5 passes
≈ **13,300 examples** (~3.1x v4, matching the dispatch's "~3x").

| job | est. examples | steps (n/4) | rate | estimate |
|---|---|---|---|---|
| 8b-domainA-v5 | ~4,600 | ~1,150 | 2.35 s | **~45 min** |
| 8b-domainB-v5 | ~5,300 | ~1,325 | 2.35 s | **~52 min** |
| 8b-domainC-v5 | ~3,300 | ~825 | 2.35 s | **~32 min** |
| 30b-general-v5 | ~13,300 | ~3,325 | 37.2 s | **~34.4 h** |

Plus 3 x 45 min cooldown between jobs = 2.25 h.

**Total ≈ 39 hours**, of which the 30B is ~34.4 h — which lands squarely in
the dispatch's stated "30-35h range", independently derived from measured
throughput. The three 8B jobs together finish in **~2 h**, so ordering them
first (as specified) means the operator sees three completed adapters before
the long job starts.

Estimates scale linearly with actual banked size; the real numbers land in
`DATASET_V5_REPORT.md` and the chain prints its own recalculated ETA at
launch.

## Environment spot-check (gate item 5 targets)

- GPU by name: `NVIDIA GeForce RTX 5090` present (v4 preflight string
  `"5090"` still matches; a 4070 Ti is also present as device 1).
- Disk floor: v4 used `min_disk_free_gb: 60`; note domain-A once tripped a
  HARD stop at 57.4 GB free, so 60 GB is a real, previously-hit boundary —
  the gate checks it before arming rather than discovering it mid-queue.
- Venv imports (`unsloth`, `torch` cu128) are checked by the gate at run
  time rather than asserted here.
