# CHAIN_V5.md — operator sequence

> **STATUS (2026-07-25):** the first real generation run **halted on
> OpenRouter credit exhaustion** at 23% coverage, and the gate correctly
> refused to train on it. To finish the dataset, follow
> **`REFILL_V5.md`** — it supersedes step 2 below and starts with adding
> credit. Everything else here (gate, watcher, switches, queue) is unchanged
> and still current. Diagnosis: `V5_CONTAMINATION_DIAGNOSIS.md`.
>
> Gate item 1 is stricter now: a run must record ≥95% seed coverage and must
> not have halted on credit. A checkpoint with no `coverage` field is
> rejected as untrustworthy.

Generation → quality gate → training, unattended. You run three commands and
go to sleep; the chain does the rest and pushes to your phone.

**Nothing here has been run for real.** No API calls, no training, no merges.
Everything below is built and mock-proven (33/33 gate checks, plus the
environment probe verified against this actual machine).

---

## The three commands

### 1) Scoped re-bake of the three fixed categories (~$0.50, ~10 min)

```powershell
cd C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data\training\teacher
python run_bakeoff.py --categories screen_grounded,drive_path,recovery_replan
```

Full detail and the stop-condition are in `teacher/REBAKE.md`. **Read the
verdict before continuing.** If a slice is still pinned at 0% across every
candidate, stop — that means the seeds are wrong, not the harness, and the
14k-seed run would just burn money.

### 2) Relaunch generation with the nested provider map

```powershell
cd ..
python generate_v5.py --provider-map teacher\bakeoff_provider_map.json
```

Leave this window running. (Sanity-check first with `--dry-run` on the same
command if you want to see the effective routing and cost.)

### 3) Arm the watcher in a SECOND PowerShell window

```powershell
cd C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data
python training\chain_v5_train.py --arm
```

Then sleep. The watcher polls every 60 s; when generation reports complete it
runs the gate, and only on a full pass stages the data and launches training.

---

## What the gate checks (nothing trains unless all five pass)

| # | Check | Fails if |
|---|---|---|
| 1 | **Completion** | the generation checkpoint isn't `phase=done` (a paused or killed run must never trigger training) |
| 2 | **Integrity** | a slice is missing, a sha256 doesn't match the manifest, a line doesn't parse, or a tokenize→decode spot-check isn't exact |
| 3 | **Volume** | any category is under 60% of its pass target (e.g. `screen_grounded` under 1,800 of 3,000). Actuals always reported |
| 4 | **Anti-surrender** | within `screen_grounded` / `drive_path` / `recovery_replan`, fewer than 25% of passes are **action** behaviour. A category whose passes are all clarify/honest_failure teaches the model to give up — hard fail. Action share reported for every category either way |
| 5 | **Environment** | no 5090 by name, under 60 GB free, or the training venv can't import unsloth + torch |

On any failure: **ntfy CRITICAL**, `training\GATE_FAILED.md` written with the
specifics, and **nothing trains**.

Run the gate by hand any time without launching anything:

```powershell
python training\chain_v5_train.py --check
```

---

## ntfy messages you'll get

| Message | Meaning |
|---|---|
| `v5 chain: armed - watching for generation to finish` | Watcher is up |
| `v5 dataset ...` (progress / category targets / DONE) | Generation, unchanged from `RUN_V5.md` |
| **`v5 chain: GATE PASS — v5 training started (job 1/4: 8b-domainA-v5)`** | The good one. Training is running detached |
| **`v5 chain CRITICAL: GATE FAILED - training NOT started`** | Read `training\GATE_FAILED.md`. Nothing is training |
| `v5 chain CRITICAL: staging failed` / `launch failed` | Gate passed but the handoff broke; nothing is training |
| `Jarvis training: checkpoint #N @ step M` | Per-checkpoint from the daemon (every 25 steps) |
| `Jarvis train queue: ...` job start/complete | Per-job, with ETA and final loss |
| `v5 chain: chain paused by operator` | You pressed PAUSE-V5-CHAIN.bat, or the watcher sentinel appeared |

---

## Cancelling / pausing

**Cancel just the watcher** (before training starts) — any of:
- `Ctrl+C` in the watcher window, or
- create the file `training\chain_v5_train.PAUSE`, or
- double-click **PAUSE-V5-CHAIN.bat**

The watcher exits **without** launching training.

**Pause anything, any stage** — double-click **`Desktop\PAUSE-V5-CHAIN.bat`**.
It stops whichever of the three stages is live (generation / watcher /
training), gracefully: the in-flight step or task finishes, a full checkpoint
is written, then it stops. Nothing is killed, nothing is lost. Safe to
double-click when nothing is running (it says so).

**Resume** — double-click **`Desktop\RESUME-V5-CHAIN.bat`**. It clears all
three sentinels and re-arms the right stage: mid-queue training resumes from
its last checkpoint (`--resume auto`, never step 0); if generation finished it
re-arms the watcher; if generation is unfinished it prints the relaunch
command rather than spending money on your behalf.

A training pause can take a few minutes — one 30B step is ~37 s plus the
checkpoint write. Leave the window open until it prints the summary.

---

## The queue that runs

Short jobs first, longest last (you're home at the start; three adapters are
banked before the long job begins):

| # | Job | Data | Estimate |
|---|---|---|---|
| 1 | `8b-domainA-v5` | `train_v5_domainA.jsonl` | ~45 min |
| 2 | `8b-domainB-v5` | `train_v5_domainB.jsonl` | ~52 min |
| 3 | `8b-domainC-v5` | `train_v5_domainC.jsonl` | ~32 min |
| 4 | `30b-general-v5` | `train_v5_big.jsonl` | **~34.4 h** |

Plus 45 min cooldown between jobs. **Total ≈ 39 h.** Estimates come from
measured v4 throughput (30B 37.2 s/step, 8B 2.35 s/step) and were confirmed by
the real queue runner's own ETA calculation (36.5 h + cooldowns). They scale
with the actual banked size.

Recipe is the proven v4 QLoRA one, unchanged: r32/α64, 2 epochs, lr 1e-4,
ctx 4096, checkpoint every 25 steps, 400 W power cap, disk guard active.

## Where things land

- **Adapters:** `C:\Users\NEILG\Desktop\jarvis_adapter_bank\<job>\` — backed up
  with a manifest + sha256 immediately after each job, before the next starts.
- **Checkpoints:** `Jarvis\training\runs_queue\<job>-v5\` (every 25 steps).
- **Logs:** `Jarvis\training\logs\queue_v5_orchestrator.log` and
  `Jarvis\training\logs\<job>.log`.
- **Queue state:** `Jarvis\training\queue_state_v5.json` (separate from v4's,
  so the v4 run stays readable).
- **Staged data:** the chain copies the worktree bank into
  `Jarvis\training\data\` and re-verifies sha256 **after** the copy.

---

## **ALL MERGES WAIT FOR THE OPERATOR**

**The chain produces ADAPTERS ONLY. It never merges, never quantizes, never
repoints the live brain, and never touches Ollama beyond unloading it to free
the 5090.**

**The 30B fp16 merge is a RunPod job you run by hand on your return, per
`training/MERGE_V3_RUNBOOK.md`. Do not merge on-box. Nothing in this chain
will do it for you, and that is deliberate — a bad merge is the one step that
can damage the running assistant.**

Eval is likewise a separate, manual step. When you wake up you should have
four adapters and a queue log, nothing else changed.

---

## If something looks wrong

- `training\GATE_FAILED.md` exists → read it; it names every failing check with
  specifics. Fix, then `--check` until it passes, then `--arm` again.
- Watcher exited quietly → check for a leftover `chain_v5_train.PAUSE`.
- Training didn't survive a reboot → the launcher fell back to a detached spawn
  because the Task Scheduler task couldn't be registered (that needs an
  elevated shell). Re-arm, or register `JarvisTrainQueueV5` once from an admin
  prompt. The watcher log says which path it took.
- `--force` skips the gate entirely. It exists for you, not for the chain, and
  it logs loudly. Don't use it to paper over a gate failure you haven't read.
