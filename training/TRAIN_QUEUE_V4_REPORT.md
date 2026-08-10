# Training Queue v4 — Launch & Handoff Report

**Status: LAUNCHED, DETACHED, RUNNING.** Generated at deploy time (2026-07-16).
This report is written at launch (not queue completion) because the queue runs
unattended for hours under Windows Task Scheduler, independent of the agent
session that started it. Live/final numbers land in the adapter-bank manifests
and `queue_state.json` (see below); the running orchestrator fires ntfy at every
milestone including full-queue completion.

---

## 1. What was found vs. written

| Component | Outcome |
|---|---|
| `train_daemon.py` | **Restored** from git HEAD (was deleted in working tree). Proven Phase-4 daemon: checkpoint-on-`save_steps`, PAUSE sentinel, `--resume auto`, ntfy on start/checkpoint/complete/fail, `--power-limit` with restore. Unchanged. |
| `train_qlora.py` | **Restored** from git HEAD (was deleted in working tree). Proven Unsloth QLoRA trainer (v2/v3 recipe): 5090-pinned via `gpu_guard`, Ollama VRAM evict, assistant-masked SFT, checkpoint/resume. Unchanged. |
| `run_train_queue.py` | **Written new.** No prior orchestrator existed in git history or on disk (the queue was never automated before — v1/v2/v3 were run one job at a time via the daemon). Modeled on the daemon's proven interface. |
| `scripts/run_queue_launcher.cmd` | **Written new.** Detached Task Scheduler entrypoint (UTF-8 + HF symlink-free env, rolling log). |
| `configs/queue_v4.yaml` + 4 job configs | Pre-existing (this branch). Adjusted: `save_steps` 30→**25** (mission spec), added `cooldown_min_between_jobs: 45` and `power_limit_watts: 400`, fixed domain-B/C comment typos. |

The orchestrator NEVER merges, quantizes, or repoints the live brain, and never
imports `supervisor.py` / `killswitch.py` / `brain` / `llm`.

## 2. Pre-launch validation (the operator's "double-check")

All performed on the **smallest job path (8B)** before committing to the run:

- **Parse/import:** `run_train_queue.py` imports clean; `queue_v4.yaml` + all 4 job
  configs parse.
- **Dry-run:** queue plan, per-job ETA, preflight (5090 present, disk, Ollama
  evict), and boot-resume detection all correct. Caught & fixed a real latent
  bug: a non-ASCII char in a log line crashed on the Windows cp1252 console —
  now forces UTF-8 for the orchestrator and every daemon subprocess.
- **Real training smoke (8B, domain-C data):** trained 4 steps, **checkpointed
  every 2 steps** (checkpoint-2/-4), loss descending 4.1→2.5, ntfy fired
  end-to-end; peak 8.6 GiB.
- **Resume-from-checkpoint:** re-ran with higher `max_steps` + `--resume auto`;
  it resumed at **step 5** (from checkpoint-4, not from 0), trained to 8. Proven.
- **`--power-limit 400`:** soft-failed with "Insufficient Permissions" (process
  not elevated) and **proceeded at full power** — the documented non-admin path.
- **Orchestrator stats/backup/manifest path:** `read_job_stats` + `backup_adapter`
  verified against the smoke output (copies exactly `adapter_config.json` +
  `adapter_model.safetensors` + tokenizer; excludes checkpoint dirs).
- Throwaway smoke artifacts (config, `runs_queue/_smoke`) discarded.

## 3. Detachment (verified, Phase 3.1)

- **Task:** `JarvisTrainQueueV4` (Windows Task Scheduler), State **Running**,
  `ExecutionTimeLimit = PT0S` (**unlimited** — the 72h default would have killed
  a long queue), `MultipleInstances = IgnoreNew`, restart-on-failure (3×/2min),
  trigger **AtLogOn** for boot-resume.
- **Process tree:** launcher `cmd.exe` → `run_train_queue.py` → `train_daemon.py`,
  all rooted in **`svchost.exe` hosting the "Schedule" service** — NOT the agent
  terminal. Closing the window, ending the agent, or logging out does not stop it.
- **Live heartbeat at launch:** job 1 (30B) tokenized 4,324 examples → 1,082
  steps, LoRA attached (1.28B/31.8B, 4.04%), **step counter advancing**, 5090 at
  ~100% util / ~32 GB. "DETACHED OK — safe to close" ntfy sent.

## 4. Queue plan

Sequential, 30B first (main experimental result banked earliest), then the three
domain-8B specialists. Same proven recipe (r32/α64, 2 epochs, lr 1e-4, ctx 4096);
only model + data differ. Trace categories (action/clarify/honest_failure) remain
**behaviors, never a split** — every job trains the full mix.

| # | Job | Base model | Data | Steps | Est. wall (live pace) |
|---|---|---|---|---|---|
| 1 | `30b-general` | Qwen3-30B-A3B-bnb-4bit | `train_v4_big.jsonl` (4324) | 1082 | ~24–27h (stabilized ~90s/it; between the v2 57h estimate and the transient ~30s first step) |
| 2 | `8b-domainA` | Qwen3-8B-unsloth-bnb-4bit | `train_v4_domainA.jsonl` (1508) | ~377 | ~2–4h |
| 3 | `8b-domainB` | Qwen3-8B-unsloth-bnb-4bit | `train_v4_domainB.jsonl` (1733) | ~433 | ~2–4h |
| 4 | `8b-domainC` | Qwen3-8B-unsloth-bnb-4bit | `train_v4_domainC.jsonl` (1083) | ~271 | ~2–3h |

45-min thermal cooldown between jobs. One `--resume auto` retry per job, then
auto-skip to the next. **Per-job final stats (steps, final loss, wall time, peak
VRAM) are written on completion** to each adapter's `manifest.json` and mirrored
into `queue_state.json` — consult those for the authoritative numbers.

## 5. Dataset matrix (banked v4-big — verified this session)

sha256 of all four files matches `train_v4_big.manifest.json`. Total **4,324**,
every domain×category cell ≥ 250.

| category \ domain | A (system) | B (files) | C (info) |
|---|---|---|---|
| action | 545 | 803 | 362 |
| clarify | 462 | 582 | 427 |
| honest_failure | 501 | 348 | 294 |

## 6. Adapter bank

Each job, on completion, backs up its final adapter **before the next job starts**:

```
C:\Users\NEILG\Desktop\jarvis_adapter_bank\<job>\
    adapter_config.json  adapter_model.safetensors  tokenizer*  train_stats.json  manifest.json
```
Jobs: `30b-general`, `8b-domainA`, `8b-domainB`, `8b-domainC`. Live checkpoints
(every 25 steps) live under `training/runs_queue/<job>/` (gitignored).

## 7. Operator next-steps on return (merges + eval — NOT done here)

Merges are **deferred** by design; the live brain is untouched. On your return:

1. **Per-adapter merge (RunPod, fp16):** for each banked adapter, merge onto its
   fp16 base and export, per **`training/MERGE_V3_RUNBOOK.md`**. Do the 30B first.
2. **4-way eval / promotion gate:** stock brain vs **30B-v4 generalist** vs each
   **8B specialist**, against the promotion gate — this is the generalist-vs-
   specialists experiment the dataset was built to settle. Only promote a new
   brain if it clears the gate.
3. Do **not** repoint the live brain until eval passes.

## 8. Monitoring & controls (while detached)

- **ntfy** (topic in `Jarvis/.env`): queue start, each job start (ETA), each
  checkpoint (step), each job completion (loss + next ETA), full-queue completion,
  and any hard-stop/error.
- **Logs:** `training/logs/queue_v4_orchestrator.log` + `training/logs/<job>.log`
  (gitignored by repo policy — `*.log`).
- **State:** `training/queue_state.json` (gitignored; rewritten each transition).
- **Pause:** create `training/PAUSE` → the current job checkpoints and stops
  cleanly; re-running the task resumes it.
- **Stop entirely:** `Stop-ScheduledTask -TaskName JarvisTrainQueueV4` (checkpoints
  are preserved; re-run resumes).
- **Boot-resume:** on next logon the task re-enters and resumes the in-progress
  job from its last checkpoint (stale-lock detection handles hard crashes).

## 9. Known caveats

- **Power cap not applied:** the session isn't elevated, so `nvidia-smi -pl 400`
  soft-failed; the 5090 runs at full power (handled, logged, non-fatal). To cap,
  re-create the task elevated or set the limit once manually as admin.
- **Boot-resume requires logon:** the task triggers AtLogOn (no stored password —
  passwords are never entered). With autologin it resumes automatically after a
  reboot; without it, it resumes when you next log in.
- **ETA:** the ntfy "≈68.5h" used the pessimistic v2 dense estimate; the DETACHED-OK
  ntfy's "~9h" was extrapolated from the transient first step. Stabilized 30B pace
  is ~90s/it → job 1 ~24–27h, whole queue roughly ~32–38h + cooldowns. The
  authoritative numbers are the per-job-completion ntfy and each `manifest.json`;
  trust those over any launch-time estimate.
