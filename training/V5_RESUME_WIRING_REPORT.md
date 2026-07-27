# v5 Resume Wiring — Fix Report

**Date:** 2026-07-27 · **Branch:** `fix/v5-resume-wiring` (main) + `fix/v5-contaminated-run` (worktree)
**Training was NOT started or stopped. No checkpoint was touched.**

---

## 0. State of the machine when this work began

**A v5 run was already live** — the operator resumed it at 16:43:22, ~90 s before
this task started. All work below was done on files the running processes do not
re-read, and nothing was started, stopped, or deleted.

```
run_train_queue.py --queue configs/queue_v5.yaml            pids 21268 / 29392
train_daemon.py --config configs/queue_30b_general_v5.yaml
                --power-limit 400 --resume auto             pids 36200 / 47488
disk_guard.py --floor-gb 20.0                               pids 54328 / 36996
5090: 17,221 MiB used — loading weights, resuming from checkpoint-587
```

---

## 1. Ground truth (verified before any edit)

### 30b-general-v5 checkpoint — found, intact, exactly where resume looks

| Fact | Value |
|---|---|
| Newest checkpoint | `runs_queue/30b-general-v5/20260727-011655/checkpoint-587` |
| Size | **7.3 GB** (adapter 5,140,199,640 B + optimizer 2,610,900,965 B + scheduler/RNG/trainer_state) |
| `trainer_state.global_step` | **587** of `max_steps` **3294** (epoch 0.357) |
| Previous checkpoint | `checkpoint-575`, 7.3 GB (`save_total_limit: 2` working) |
| `daemon_state.json` | `status: paused`, `global_step: 587`, `resume_hint: --resume auto` |

**Why the operator's `checkpoint-*` listing came back empty:** checkpoints are one
level deeper than expected. `--resume auto` scans `runs_dir`'s *immediate subdirs*
for one containing a `checkpoint-*`, so they live at
`runs_queue/<job>/<timestamp>/checkpoint-<step>`. A glob on
`runs_queue/30b-general-v5/checkpoint-*` matches nothing even with 14.6 GB of
checkpoints present. Nothing was lost — it was a listing-depth artifact, now
covered by a regression test.

### `status="running"` means RESUME, not skip

`run_train_queue.py` passes `--resume auto` **iff** the job's status is exactly
`"running"`; `"pending"` starts fresh at step 0 and `"skipped"` skips the job. So a
stale `"running"` left by a dead process is the **correct** state to resume from,
not corruption. Confirmed live — the running daemon's own command line carries
`--resume auto`, and `queue_state_v5.json` records `"resumed": true`.

### Throughput — the ~34 h estimate was ~1.9× optimistic

`train_stats.json` from the paused run is authoritative:

```
train_runtime_s 42,139.78   train_steps 587   ->  71.79 s/step
peak_vram_gib 31.76         tokens_per_sec 41.2
```

| | Advertised | Measured |
|---|---:|---:|
| s/step | 37.2 (`est_min_per_step: 0.62`) | **71.8** |
| 30B total (3,294 steps) | ~34.0 h | **~65.7 h** |
| Remaining from step 587 | — | **~54.0 h** |

Both match the operator's figures. The static rate was measured on the **v4** 30B
and carried forward unchanged. Peak VRAM of 31.76 GiB on a 32 GiB card is the
likely cause of the slowdown — it is running right at the edge — but that is an
observation, not a verified diagnosis.

---

## 2. Root cause

Every operator switch hardcoded v4:

| File | Hardcoded |
|---|---|
| `resume_training.py` | `STATE=queue_state.json`, `TASK_NAME="JarvisTrainQueueV4"`, `JOB="30b-general"`, `LAUNCHER=run_queue_launcher.cmd` |
| `pause_training.py` | `STATE=disk_guard.STATE` (v4), `JOB="30b-general"` |
| `disk_guard.rehold()` | the literal string `"30b-general"`, into the v4 state file |

`chain_v5_switch.cmd_resume()` handed off to `resume_training.py` blind, so
pressing **RESUME-V5-CHAIN.bat** cleared a hold on the *completed v4* 30B and ran
`JarvisTrainQueueV4`. That queue's jobs are all complete, so it exited in ~30 s —
and it looked like a successful resume. Hence the operator's output:

```
hold cleared: 30b-general 'completed' -> 'running'        <- v4 job
launched DETACHED via Task Scheduler task 'JarvisTrainQueueV4'
```

Two secondary defects in the same family:

- **`run_queue_v5_launcher.cmd` did not exist in the main repo.** It lived only in
  the `jarvis-v5-data` worktree, while the venv, Task Scheduler action and
  `run_train_queue.py` all live in `training/`. Any fallback launch reaching for it
  failed. (`QUEUE_V5_REORDER.md` §9 pointed at the worktree path, which existed —
  but the main-repo copy the launch path needs did not.)
- **`disk_guard.rehold()` would have mis-fired on the live v5 run.** A disk-floor
  trip would have stopped training via the sentinel but marked the *wrong job in
  the wrong file*, leaving the live job `"running"` — so the next launch would walk
  straight back into a full disk. disk_guard is running right now, so this was live
  exposure, not theory.

`run_train_queue.py` has no `--resume` flag, and correctly so: resume is implied by
job status, not a CLI switch. Nothing to fix there.

---

## 3. The fix

**`queue_registry.py` (new)** — one source of truth for which queue is live.
Detection reads the state files and prefers a queue with a `"running"` job, tie-
breaking on the most recently updated file, so a stale v4 record cannot outrank a
live v5 one. Adding a v6 means one `QueueSpec`, not edits to four scripts. It also
centralises `--resume auto` semantics and the checkpoint scan. Read-only.

**`resume_preflight()` — the step-0 abort guard.** Refuses to resume when
checkpoints exist that `--resume auto` would not pick up, or when the target is a
weightless stub, and reports the step it *would* continue from. It bails without
touching state rather than silently restarting at 0.

> The guard's existence scan deliberately looks *wider* than resume does — catching
> "checkpoints exist but resume cannot see them" requires looking where resume
> doesn't. The test caught this: the first version scanned only one depth and
> returned a cheerful fresh-start verdict on a run dir holding a real checkpoint.

**Switches rewired** — `resume_training.py`, `pause_training.py`,
`disk_guard.rehold()` and `chain_v5_switch.py` all resolve through the registry.
The v5 chain switch additionally *refuses* to resume anything that isn't v5, and
propagates a non-zero exit instead of always reporting success.

**Elevation handled honestly.** `schtasks /Create /RL HIGHEST` needs an elevated
shell; without it the create fails and the code quietly falls back to a detached
spawn that dies on reboot. It now self-registers when already elevated, and
otherwise prints the exact command and says plainly that the fallback is not
reboot-proof.

**ETA corrected** — measured rate preferred over the static estimate, remaining
rather than total, and the step formula fixed from `ceil(n*epochs/(bs*ga))` (3293)
to `ceil(n/(bs*ga))*epochs` (**3294**, matching the live trainer's `max_steps`).

---

## 4. Tests — 27/27, all against fixtures

`python training/test_queue_resume_wiring.py` — no GPU, no training, no contact
with live state or any real checkpoint.

```
detect: resolves to v5 (not v4) when both say running
detect: yields the v5 Task Scheduler task
detect: yields the v5 launcher, never the v4 one
detect: names the v5 job, not '30b-general'
detect: a fully completed v4 is never selected, even when newer
stale running: status 'running' is treated as RESUME, not skip
stale running: resumes from step 587, not 0 and not 575
depth: nothing matches runs_queue/<job>/checkpoint-* (the empty listing)
depth: all_checkpoints finds it one level deeper
abort guard: FIRES when resume would restart at 0 with checkpoints present
abort guard: FIRES on a weightless stub resume target
abort guard: does NOT fire for a job with no checkpoints
eta: rate is ~71.8 s/step (not the advertised 37.2)
eta: implies ~54h remaining, not ~28h
eta: step count matches the live trainer's max_steps (3294, not 3293)
```

The "both say running" fixture reproduces the exact live situation, since the
broken resume left *both* state files claiming a running job.

**Live dry-run proof** (`resume_training.py --dry-run`, against real state):

```
queue=v5  state=queue_state_v5.json  job=30b-general-v5 (status='running')
task=JarvisTrainQueueV5  launcher=scripts/run_queue_v5_launcher.cmd
preflight OK — will continue from step 587 (checkpoint-587)
  would launch: schtasks /Run /TN JarvisTrainQueueV5
```

`--queue v4` still forces v4, so the override works in both directions.

---

## 5. ⚠ Collateral damage from the mis-targeted resume — needs your decision

The bad resume didn't just fail to start v5. It **re-ran the completed v4 30B**:
it resumed from `checkpoint-1082`, which was already at `max_steps`, so the
Trainer ran **zero steps in 0.009 s** and overwrote the metadata:

| Field | Before | Now |
|---|---|---|
| `queue_state.json` → `30b-general.status` | `completed` | `running` |
| `queue_state.json` → top-level `status` | `complete` | `running` |
| `30b-general.final_loss` | `0.30154196942800077` | `0.0` |
| `runs_queue/30b-general/.../train_stats.json` | real run | `train_runtime_s: 19.37`, `final_loss: 0.0` |
| `jarvis_adapter_bank/30b-general/manifest.json` | real run | `final_loss: 0.0` (rewritten 16:12) |

**The weights are fine.** Verified by sha256: the bank's
`adapter_model.safetensors` is byte-identical (`b85a32f34c264997adb49224…`) to the
untouched `checkpoint-1082` copy from Jul 24. A 0-step resume reloads and re-saves
the same tensors. Only metadata was damaged.

**Why it still matters:** while `30b-general` reads `"running"`, the v4 queue looks
in-progress. Today detection still picks v5 (its state file is newer), but once v5
finishes, v4 becomes the "active" queue and the next resume would re-run that
completed job again.

**I did not apply this repair** — writing to a live queue state file was blocked,
and it is your call anyway. It ships as a reviewable, dry-run-by-default script:

```
cd C:\Users\NEILG\Desktop\Jarvis\training
.venv\Scripts\python.exe restore_v4_state.py            # dry run, shows the diff
.venv\Scripts\python.exe restore_v4_state.py --apply    # backs up, then writes
```

One judgement call in it: `final_loss 0.30154196942800077` is the value
`queue_state.json` itself carried on 2026-07-26, the day before the clobber. It no
longer exists anywhere on disk — `train_stats.json` and the bank manifest were both
overwritten with `0.0`. If you'd rather not restore a number that can't be
re-derived from disk, use `--apply --status-only`, which fixes only the status.
The script leaves the bank manifest and `train_stats.json` untouched either way;
both still read `0.0`.

---

## 6. Task Scheduler — `JarvisTrainQueueV5` is still not registered

```
task JarvisTrainQueueV5: NOT registered
task JarvisTrainQueueV4: registered
```

So the current live run was started by a **detached spawn**. It survives closing
the terminal but **not a reboot** — mid-way through a ~54 h job that is worth
knowing. To make it reboot-proof, run this **once in an Administrator terminal**:

```
schtasks /Create /TN JarvisTrainQueueV5 /TR "\"C:\Users\NEILG\Desktop\Jarvis\training\scripts\run_queue_v5_launcher.cmd\"" /SC ONCE /ST 00:00 /F /RL HIGHEST
```

Registering it does **not** start anything — `/SC ONCE /ST 00:00` only defines the
task. `resume_training.py` prints this same command whenever the task is missing,
and self-registers if it happens to be running elevated.

---

## 7. The one documented launch command

```
C:\Users\NEILG\Desktop\Jarvis\training\scripts\run_queue_v5_launcher.cmd
```

Created this session in the main repo. It carries `--queue configs/queue_v5.yaml`
explicitly — without that argument `run_train_queue.py` defaults to
`configs/queue_v4.yaml`, which is precisely how the "resume" managed to do nothing.
A copy remains in the worktree; keep them in sync.

Operator paths, unchanged in shape:

| Action | Command |
|---|---|
| Check what resume would do | `python resume_training.py --dry-run` |
| Check the whole chain | `python chain_v5_switch.py --status` (worktree) |
| Validate the queue, start nothing | `python validate_queue_v5.py` |
| Pause | `Desktop\PAUSE-V5-CHAIN.bat` |
| Resume | `Desktop\RESUME-V5-CHAIN.bat` |

`PAUSE-V5-CHAIN.bat` and `RESUME-V5-CHAIN.bat` themselves were **not edited** —
they only write/delete sentinels and call `chain_v5_switch.py`, which is where the
v4 targeting actually lived. They now resolve to v5 through the registry.

---

## 8. Files changed

**Main repo — `fix/v5-resume-wiring`:**

| File | Change |
|---|---|
| `training/queue_registry.py` | **new** — live-queue detection, `--resume auto` semantics, checkpoint scan, resume preflight/abort guard, measured throughput, elevation helpers |
| `training/test_queue_resume_wiring.py` | **new** — 27 fixture checks |
| `training/scripts/run_queue_v5_launcher.cmd` | **new** — the missing launcher |
| `training/restore_v4_state.py` | **new** — reviewable v4 repair, dry-run by default, **not applied** |
| `training/resume_training.py` | registry-driven; `--queue`/`--job`/`--dry-run`; step-0 abort guard; elevation check |
| `training/pause_training.py` | holds the detected queue's job; full-depth checkpoint report |
| `training/disk_guard.py` | `rehold()` targets the live job, with a v4 fallback so a trip can never crash |
| `training/run_train_queue.py` | `job_eta()` measured-rate ETA; step formula fixed |
| `training/validate_queue_v5.py` | measured-rate ETA, remaining-not-total, progress line |
| `training/V5_RESUME_WIRING_REPORT.md` | **new** — this report |

**Worktree `jarvis-v5-data` — `fix/v5-contaminated-run`:**

| File | Change |
|---|---|
| `training/chain_v5_switch.py` | resolves the target through the registry, passes `--queue` explicitly, refuses non-v5 and failed preflights, surfaces the target in `--status` |

**Untouched:** `killswitch.py`, `supervisor.py`, `brain/`, `llm.py`, `.env`, every
checkpoint, every adapter, all per-job recipe YAMLs, `queue_state_v5.json`, and the
live training processes. No training was started or stopped.
