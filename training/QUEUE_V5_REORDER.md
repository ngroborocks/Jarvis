# v5 Training Queue — Reorder Report (30B generalist first)

**Date:** 2026-07-26 · **Branch:** `chore/v5-queue-reorder` (main repo) +
`fix/v5-contaminated-run` (worktree) · **Training was NOT started.**

---

## 0. Read this first — the brief's premise was wrong (in our favour)

The task said training was *"PAUSED mid-job on 8b-domainA-v5"* and told me to
preserve that job's checkpoint. **There is no such checkpoint. v5 training has
never started.** The chain is paused one stage earlier, at the *watcher*.

Evidence, all four independent:

| Check | Expected if domainA-v5 had run | Actual |
|---|---|---|
| `training/queue_state_v5.json` (the v5 state file) | exists, domainA `running` | **does not exist** |
| `training/runs_queue/*-v5/` | `8b-domainA-v5/` with `checkpoint-N/` | **absent** — only the four v4 dirs (`30b-general`, `8b-domainA/B/C`) |
| `training/logs/` | `8b-domainA-v5.log`, `queue_v5_orchestrator.log` | **absent** — newest queue log is `queue_v4_orchestrator.log` |
| `training/queue_state.json` | — | this is the **v4** state: all four v4 jobs `completed`. Untouched by this work. |

What `PAUSE-V5-CHAIN.bat` actually caught at 17:00:59 was the **watcher stage**
— `chain_v5_train.py --arm`, which polls for generation to finish and then
launches training. Its own help text names this case: *"watcher — exits WITHOUT
starting training."*

**Consequence: the reorder was strictly simpler and safer than briefed.** There
was no partial checkpoint to protect, nothing to renumber, and no risk of
restarting a job at step 0. Scope item 2 ("mark 8b-domainA-v5 PENDING with its
checkpoint path intact") is **moot** — see §4.

---

## 1. Preconditions verified

| Precondition | Result |
|---|---|
| No active training process | **PASS** — only two `chain_v5_train.py --arm` watchers (PIDs 2136, 47248). No `train_daemon.py`, no `run_train_queue.py`. |
| GPU idle | **PASS** — 5090: 581 MiB / 32,607 MiB, 3% util, 18.6 W. `ollama ps` empty (nothing resident). |
| PAUSE sentinels present | **PASS** — all three: `training/PAUSE`, `jarvis-v5-data/training/chain_v5_train.PAUSE`, `jarvis-v5-data/training/teacher/PAUSE` (all written 17:00:59). |
| Datasets staged + sha256-verified | **PASS** — all four slices match `train_v5_big.manifest.json`. |

Dataset verification (recomputed, not trusted from the manifest's own report):

| Slice | Examples | sha256 |
|---|---:|---|
| `train_v5_big.jsonl` | 13,171 | `82b4fd3b40b0…` **verified** |
| `train_v5_domainA.jsonl` | 5,047 | `2812632fdacd…` **verified** |
| `train_v5_domainB.jsonl` | 5,472 | `cb2788381c71…` **verified** |
| `train_v5_domainC.jsonl` | 2,652 | `e7152cbb2fbc…` **verified** |

---

## 2. Order — before and after

**Before** (8B specialists first, longest job last):

```
1. 8b-domainA-v5    configs/queue_8b_domainA_v5.yaml    data/train_v5_domainA.jsonl
2. 8b-domainB-v5    configs/queue_8b_domainB_v5.yaml    data/train_v5_domainB.jsonl
3. 8b-domainC-v5    configs/queue_8b_domainC_v5.yaml    data/train_v5_domainC.jsonl
4. 30b-general-v5   configs/queue_30b_general_v5.yaml   data/train_v5_big.jsonl
```

**After** (30B generalist first, as requested):

```
1. 30b-general-v5   configs/queue_30b_general_v5.yaml   data/train_v5_big.jsonl      ~34.0 h
2. 8b-domainA-v5    configs/queue_8b_domainA_v5.yaml    data/train_v5_domainA.jsonl  ~49 min
3. 8b-domainB-v5    configs/queue_8b_domainB_v5.yaml    data/train_v5_domainB.jsonl  ~53 min
4. 8b-domainC-v5    configs/queue_8b_domainC_v5.yaml    data/train_v5_domainC.jsonl  ~26 min
```

30B base is `unsloth/Qwen3-30B-A3B-bnb-4bit` as specified. **No hyperparameter
changed** — r32/alpha64, 2 epochs, lr 1e-4, ctx 4096, `save_steps: 25`,
`save_total_limit: 2`, 400 W cap, 45 min cooldown, adapter backup to
`Desktop\jarvis_adapter_bank\<job>\`, one `--resume auto` retry, ntfy per
checkpoint with ETA — all carried over untouched. The per-job `.yaml` recipe
files were not edited at all; only `queue_v5.yaml` (order) changed.

**Honest cost of this order:** nothing is banked for the first ~34 h. Under the
old order three adapters existed inside ~2.5 h. An early 30B failure now leaves
the run with zero adapters — the mitigations are auto-resume from the last
25-step checkpoint and disk_guard (§5).

---

## 3. ⚠ The footgun this reorder walked into — two copies of `queue_v5.yaml`

`queue_v5.yaml` exists in **two** places, and the one in `training/` is *not*
the source of truth:

- `jarvis-v5-data\training\configs\queue_v5.yaml` — **git-tracked, authoritative**
- `Jarvis\training\configs\queue_v5.yaml` — **untracked staged copy**

`chain_v5_train.stage_dataset()` (chain_v5_train.py:455-462) copies the worktree
configs *over* the main ones immediately before launching. **A reorder applied
only to `training/configs/` would have been silently reverted seconds before
training started, and the queue would have run in the old order.**

Both copies were therefore edited and are byte-identical. The new validator
(§6) checks this on every run and fails loudly on drift — verified by injecting
a one-line difference and confirming it was caught, then restoring.

---

## 4. Queue state — nothing to preserve, nothing hand-edited

`queue_state_v5.json` **does not exist** and was deliberately not hand-created.
`run_train_queue.load_state()` (line 179) creates it on first run with every job
`pending`, in the YAML's order. Hand-authoring it would only risk baking in a
stale order.

- **Preserved domainA-v5 checkpoint path + step: N/A — no v5 checkpoint exists
  on disk.** The job has never run. It will start cleanly at step 0 as job 2/4.
- The **v4** artifacts are untouched and remain resumable/readable:
  `training/queue_state.json` (v4, all completed), `runs_queue/8b-domainA/…`,
  and the four banked v4 adapters in `Desktop\jarvis_adapter_bank\`.
- `save_state()` is now skipped during `--dry-run`, so validating the queue no
  longer creates the state file as a side effect.

---

## 5. 30B-specific safety (this box paged badly on the v4 30B run)

| Requirement | Status |
|---|---|
| ≥ 80 GB free before the 30B starts | **Implemented + passing.** `min_disk_free_gb: 80` on the 30B job; **236.0 GB free** now. |
| Abort loudly if not | **Yes** — HARD-stop, job marked `blocked`, max-priority ntfy, queue exits rc 2. |
| disk_guard 20 GB floor active | **Was NOT active — now wired.** See below. |
| Ollama unloaded from the 5090 | **PASS** — `ollama ps` empty; 5090 at 581 MiB. The runner also evicts before every job. |
| Honest ETA | **~34.0 h** for the 30B. See §7. |

**Per-job disk floor.** `preflight()` only read the queue-wide floor (60 GB) and
ignored its `job_name` argument entirely. It now accepts the job entry and takes
`max(queue_floor, job_floor)` — the floor can only ever be **raised**, so a typo
in one entry cannot weaken the gate. v4 queues, which have no per-job key, are
unaffected (verified by dry-running `queue_v4.yaml`).

**disk_guard was a real gap.** Nothing in the v5 launch path armed it — only the
v4 `RESUME-TRAINING.bat` → `resume_training.py` did. `run_queue_v5_launcher.cmd`
goes straight to `run_train_queue.py`, which never referenced `disk_guard`. **A
34-hour unattended 30B would have run with no disk floor guard at all**, which
is exactly the failure that produced the v4 weightless-checkpoint stub. The
queue runner now arms it at job start (`arm_disk_guard: true`,
`disk_guard_floor_gb: 20`): idempotent, detached, never fatal, and skipped
during dry runs.

---

## 6. Validation command (starts nothing)

```
cd C:\Users\NEILG\Desktop\Jarvis\training
.venv\Scripts\python.exe validate_queue_v5.py
```

Read-only: trains nothing, writes nothing, arms nothing, and does **not** unload
Ollama (it only reports residency). Prints resolved order, base model, config +
data paths, example counts, step counts, per-job ETAs, and per-job disk floors;
verifies dataset sha256s, worktree↔main config drift, GPU, disk, disk_guard and
queue state. Exit 0 = ready, exit 1 = at least one FAIL. **Current result: 10/10
PASS.**

The built-in planner also works and now shows the numbered order and per-job
floors without side effects:

```
.venv\Scripts\python.exe run_train_queue.py --queue configs/queue_v5.yaml --dry-run
```

---

## 7. Honest ETAs

Measured from the actual staged slices; `steps = ceil(examples × 2 epochs / 8)`.
Rates are measured from the completed v4 run (30B 37.2 s/step, 8B 2.35 s/step).

| # | Job | Examples | Steps | ETA |
|---|---|---:|---:|---:|
| 1 | 30b-general-v5 | 13,171 | 3,293 | **~34.0 h** |
| 2 | 8b-domainA-v5 | 5,047 | 1,262 | ~49 min |
| 3 | 8b-domainB-v5 | 5,472 | 1,368 | ~53 min |
| 4 | 8b-domainC-v5 | 2,652 | 663 | ~26 min |
| | training subtotal | | | ~36.2 h |
| | 3 × 45 min cooldown | | | ~2.25 h |
| | **TOTAL** | | | **~38.4 h** |

The 30B is **3.04×** its v4 step count (1,082 → 3,293), so it moves from v4's
~11.2 h to ~34 h. That lands inside the brief's expected 30-35 h. It is a data
volume increase, not a regression. Treat ±10% as normal (thermal throttling at
the 400 W cap, checkpoint writes).

---

## 8. ⚠ Before you resume: two stale watchers are hung

`chain_v5_train.py --arm` PIDs **2136** and **47248** (both started 13:45:19) are
still alive at 19:22, more than two hours after the 17:00:59 pause. They poll
every 60 s and check the pause sentinel *first*, so they should have exited
within a minute. Both are idle (CPU flat over a 5 s sample), so **nothing is at
risk right now** — but they will not reliably act on a resume either, and
`RESUME-V5-CHAIN.bat` would add a *third* watcher on top of them.

Kill them first. This is safe: they hold no training state and no v5 job exists.

```
taskkill /PID 2136 /F
taskkill /PID 47248 /F
```

(If the PIDs have changed, list them with:
`Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Select ProcessId,CommandLine`)

---

## 9. EXACT command to resume the queue in the new order

The quality gate was re-run just now and **PASSES** (completion phase=done,
coverage 135%, sha256 integrity, volume, anti-surrender, environment), so the
chain will proceed to launch rather than halt.

### Recommended — the full gated chain

1. Kill the two stale watchers (§8).
2. Double-click **`Desktop\RESUME-V5-CHAIN.bat`**.

It clears all three sentinels, sees generation `phase=done` with no training
running, and re-arms one watcher. That watcher re-runs the gate, stages the
worktree configs + data into `training\` (sha256 re-verified after copy), unloads
Ollama, and launches the queue detached via Task Scheduler task
`JarvisTrainQueueV5` → `run_train_queue.py --queue configs/queue_v5.yaml`.
**Job 1/4 will be `30b-general-v5`.**

### Alternative — skip the chain, launch the queue directly

Valid because the datasets and configs are already staged and verified identical
to the worktree (§3). Note it skips the quality gate.

```
del "C:\Users\NEILG\Desktop\Jarvis\training\PAUSE"
del "C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data\training\chain_v5_train.PAUSE"
C:\Users\NEILG\Desktop\Jarvis\training\scripts\run_queue_v5_launcher.cmd
```

> **Corrected 2026-07-27.** This previously pointed at the worktree copy
> (`jarvis-v5-data\training\scripts\`). The launcher now also exists in the MAIN
> repo, which is where the venv, `run_train_queue.py` and the Task Scheduler
> action live — that copy is authoritative for launching. See
> `V5_RESUME_WIRING_REPORT.md`.

**The `training\PAUSE` sentinel must be deleted either way** — `train_daemon`
checks it every step and will pause immediately if it is still there.

### Watch progress

```
training\logs\queue_v5_orchestrator.log     orchestrator
training\logs\30b-general-v5.log            job 1 (then 8b-domainA-v5.log, …)
training\logs\disk_guard.log                floor guard
```

---

## 10. How PAUSE / RESUME behave now

**Unchanged — both scripts were edited by neither this task nor its scope.**
They are stage-aware and key off sentinels and live processes, not off job
order, so the reorder does not affect them.

- **`PAUSE-V5-CHAIN.bat`** — writes all three sentinels from `cmd` first (so a
  pause lands even if the venv is broken), then reports what it caught. During
  the 30B it now catches the **training** stage: the current step finishes, a
  full checkpoint is written, then the daemon exits. Allow several minutes — one
  30B step is ~37 s plus the checkpoint write. Nothing is killed or lost.
- **`RESUME-V5-CHAIN.bat`** — deletes all three sentinels, then re-arms the right
  stage. Once the 30B has started, `chain_v5_switch.detect()` sees a `running`
  job in `queue_state_v5.json` and takes the training branch: `resume_training.py`
  → `--resume auto`, continuing from the newest checkpoint. **It never restarts
  at step 0.** As a side benefit that path also arms disk_guard, which the v5
  launcher previously did not.
- One behavioural note that is now *more* relevant: with the 30B first, a
  pause/resume cycle lands inside a 34-hour job rather than a 49-minute one.
  Resume is checkpoint-accurate to within 25 steps (~15 min of 30B work).

---

## 11. Files changed

**Main repo — branch `chore/v5-queue-reorder`:**

| File | Change |
|---|---|
| `training/run_train_queue.py` | per-job `min_disk_free_gb` (raise-only); `arm_disk_guard()` + `disk_guard_alive()`; dry-run no longer writes state or arms the guard; numbered dry-run listing with disk floors |
| `training/validate_queue_v5.py` | **new** — read-only validator (§6) |
| `training/QUEUE_V5_REORDER.md` | **new** — this report |
| `training/configs/queue_v5.yaml` | reordered (untracked staged mirror; kept byte-identical to the worktree copy) |

**Worktree `jarvis-v5-data` — branch `fix/v5-contaminated-run`:**

| File | Change |
|---|---|
| `training/configs/queue_v5.yaml` | **the authoritative reorder** + `min_disk_free_gb: 80` on the 30B + `arm_disk_guard` |

Two branches is forced by the layout, not a choice: the tracked copy of
`queue_v5.yaml` lives in the worktree, git will not check the same branch out in
two worktrees, and editing only one of the two copies would have been reverted
by staging (§3).

**Untouched, as required:** `killswitch.py`, `supervisor.py`, `brain/`, `llm.py`,
`.env`, all per-job recipe YAMLs, `queue_state.json` (v4), every v4 run dir and
banked adapter. No training started, no merge, no quantize, no eval, no change
to the live brain.
