# REBAKE.md — re-bake the three sick categories, then relaunch

The first real bake-off found three categories failing universally across all
five candidates (`BAKEOFF_V5_REPORT.md`). That was diagnosed as a harness
defect, not a model ranking — full evidence in
`SICK_CATEGORY_DIAGNOSIS.md`. The fixes are in. This is how you verify them
for ~$0.50 and then do the real run.

## What changed and why you must re-bake

The models were never told a screen was involved. The seed's setup (which app
is open, what's on it, what has focus) reached only the simulator, so given
*"go ahead and start Rainy Day for me"* the models sensibly asked "is that an
app, a file, or something else?" and were graded FAIL. Fixes:

- the teacher now gets a short **screen-state preamble** (app, focus, and for
  the file explorer that this PC has both a `C:` and an `N:` drive) — on the
  system turn, so the training data's user turn stays clean speech;
- the simulator now **affords discovery** — `window_list` and
  `screen_describe` describe the real scenario instead of a canned
  "Notepad, Chrome, Explorer", and an unfocused `screen_locate` says why it's
  empty instead of dead-ending;
- two genuine grader miscalibrations fixed (read-only "looking" no longer
  counts as acting on a clarify seed; the focus precondition binds
  `screen_click`, not the read-only `screen_locate`).

**Re-running is required because these change what the model SEES at
generation time.** Re-grading the old traces only validated the grader fixes
(43 recovered, 0 regressions); it cannot validate the perceptual ones.

## Step 1 — dry run (free)

```powershell
cd C:/Users/NEILG/Desktop/Jarvis/jarvis-v5-data/training/teacher
python run_bakeoff.py --dry-run --categories screen_grounded,drive_path,recovery_replan
```

Expect: key present, 60 seeds/candidate (3 categories x 20), 4 candidates
(qwen dropped — see below), **~$0.43 estimated**.

## Step 2 — the scoped re-bake (~$0.50, ~10 min)

```powershell
python run_bakeoff.py --categories screen_grounded,drive_path,recovery_replan
```

Candidates default to `minimax, deepseek, glm, kimi`. **qwen was dropped**: it
never won a single category, and where it came closest it was also among the
most expensive per pass ($0.0442/pass on drive_path vs glm's $0.0268) and the
slowest (20.7s median). Re-add it with
`--candidates minimax,deepseek,glm,kimi,qwen` if you want it re-tested.

Same ntfy milestones and Ctrl+C/resume behaviour as before (see
`../RUN_BAKEOFF.md`).

### What "fixed" looks like

Compare the new `BAKEOFF_V5_REPORT.md` against these, the numbers that
triggered this whole investigation:

| slice | before | want to see |
|---|---|---|
| screen_grounded **action** | 0% across all 5 | meaningfully off the floor |
| drive_path **clarify** | 0% across all 5 | non-zero (regrade alone already got 13/25) |
| recovery_replan **action** | 0–9% | meaningfully off the floor |

If a slice is *still* pinned at zero for every candidate, do **not** relaunch
the full run — that means the seed shapes themselves are wrong, not the
harness, and the next move is re-examining those seeds
(`data/v5_seeds/<category>.jsonl`) rather than spending on 14k generations.

## Step 3 — how the new map merges

`bakeoff_provider_map.json` is now **nested**, so a winner can be picked per
behaviour:

```json
{
  "screen_grounded": {"_category": "glm", "action": "kimi", "clarify": "minimax"},
  "app_resolution": "kimi"
}
```

A scoped re-bake **merges over the existing file**: the three re-baked
categories are replaced with nested entries, and the three healthy ones
(`multi_step_plans`, `app_resolution`, `multi_step_honesty`) keep the winners
from the first bake-off in their original flat form. That mixed file is
expected and fully supported — `generate_v5.py` parses each category in
whichever shape it finds, using the behaviour-specific winner when there is
one and falling back to `_category`, then to the in-code default for any
category the file doesn't mention.

Nothing about this edits `generate_v5.py`'s built-in defaults; the map only
applies on the runs where you pass `--provider-map`.

## Step 4 — the single full relaunch

Confirm the effective routing and cost with a dry run first:

```powershell
cd ..
python generate_v5.py --dry-run --provider-map teacher/bakeoff_provider_map.json
```

It prints the effective category routing and behaviour routing. When that
looks right:

```powershell
python generate_v5.py --provider-map teacher/bakeoff_provider_map.json
```

That's the full ~13,870-seed run; everything else (pause/resume, ntfy
meanings, where results land) is unchanged — see `../RUN_V5.md`.

`--workers-per-provider` (default 10) sizes the pool for any provider the map
introduces beyond deepseek/minimax; those two keep their own
`--workers-deepseek` / `--workers-minimax` flags.

### Optional: fix one category without redoing everything

Both scripts take `--categories`, so you can top up a single category:

```powershell
python generate_v5.py --categories screen_grounded --provider-map teacher/bakeoff_provider_map.json
```

## Step 5 — after it finishes

Unchanged from `RUN_V5.md`: read `DATASET_V5_REPORT.md`, confirm the
category x domain x behaviour matrix is populated, and **stop**. Training is
a separate dispatch.
