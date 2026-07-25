# REFILL_V5.md — finish the v5 dataset after the credit halt

## What happened, in one line

**OpenRouter ran out of credit ~12 minutes in.** All 40 workers stopped with
`HTTP 402 Payment Required`; the run covered 23% of the seed pool, banked
2,131 passes, and — because a credit halt used to look identical to a clean
finish — stamped itself `phase=done`. The gate caught it on volume and
action-share. Full evidence: `V5_CONTAMINATION_DIAGNOSIS.md`.

The data was not corrupt and the teachers were not at fault. The run simply
stopped a quarter of the way through, and because each provider's seed pool
was ordered category-then-behaviour, stopping early wiped whole behaviours
instead of thinning everything evenly.

## ⚠️ Step 0 — add OpenRouter credit (nothing else will help)

~10,900 seeds remain. **Projected refill cost: ~$15, or ~$21 with the retry
pass.** Add credit at <https://openrouter.ai/credits> before starting; a
sensible float is **$30–40** so a retry pass and the Opus rescue tier have
room. No code change substitutes for this.

## Step 1 — dry run (free, and now tells you the truth)

```powershell
cd C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data\training
python generate_v5.py --dry-run --provider-map teacher\bakeoff_provider_map.json --retry-failures
```

New in this dry run: a projection computed from **rates measured on your own
traces** (single-shot, post-fix only), counting only seeds not yet attempted.
Expect roughly:

| category | remaining | projected total | 60% floor |
|---|---|---|---|
| multi_step_plans | 3,127 | 2,559 | 1,440 |
| screen_grounded | 3,927 | 2,535 | 1,800 |
| drive_path | 936 | 819 | 600 |
| recovery_replan | 1,066 | 957 | 720 |
| app_resolution | 602 | 608 | 360 |
| multi_step_honesty | 1,208 | 613 | 480 |

Every category clears its gate floor. It will shout if projected spend passes
~$60.

## Step 2 — launch the refill

```powershell
python generate_v5.py --provider-map teacher\bakeoff_provider_map.json --retry-failures
```

Same command as before plus `--retry-failures`. It **resumes** — the 3,004
good traces are already banked and their seeds are marked done, so this only
generates what's missing (including the 213 scene-blind seeds that were
quarantined and rescheduled).

`--retry-failures` makes one extra attempt per failed seed on the same
provider (hard cap: one retry per seed). Seed pools are finite, so a few
categories only reach their floor with a second attempt. Drop the flag if you
want the cheapest possible run.

## Step 3 — arm the watcher, in a SECOND window

```powershell
cd C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data
python training\chain_v5_train.py --arm
```

Then sleep. Unchanged from `CHAIN_V5.md` — gate, stage, launch training,
ntfy.

## What is different this time

| | before | now |
|---|---|---|
| run dies on credit | workers exit 0, run banked and stamped `phase=done` | workers exit 3, run stamped `phase=halted` + reason, **gate refuses it** |
| run stops early for any reason | silently banked | `coverage` recorded; under 95% → `halted` |
| a truncated run's data | whole behaviours wiped (0% action in 4 categories) | pools interleaved → a partial run is a proportional sample |
| shards | reused stale files if present | always rewritten for current routing |
| pre-fix scene-blind traces | mixed into the bank | quarantined to `teacher/quarantine/`, seeds rescheduled |
| failed seeds | one shot only | optional single bounded retry |
| `--dry-run` cost estimate | generic per-token guess | measured from your own traces, warns above ~$60 |

## If the gate still fails afterwards

Read `training\GATE_FAILED.md` — it names every failing check with actuals.

- **volume short** → run `--retry-failures` again; it only touches seeds that
  have failed, so a second invocation is cheap.
- **action share still under 25%** in `screen_grounded` / `drive_path` /
  `recovery_replan` → that would be a *real* quality signal this time rather
  than a truncation artefact, since the pools are now interleaved. Check the
  per-behaviour numbers in `DATASET_V5_REPORT.md` before spending more.
- **completion fails with "records no coverage"** → the checkpoint predates
  this fix; just re-run generation.

## Housekeeping

- Quarantined scene-blind traces: `training\teacher\quarantine\<timestamp>\`
  (full originals kept — nothing was deleted). Safe to keep or archive; never
  train on them.
- The bank, graded pool and `DATASET_V5_REPORT.md` are now gitignored working
  files. The authoritative copy remains `Desktop\jarvis_dataset_bank\`.
- **Merges still wait for you.** The chain produces adapters only.
