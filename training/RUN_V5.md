# RUN_V5.md — operator sequence for the v5 dataset generation run

Everything needed to generate, grade, and bank the v5 dataset is built and
proven on the `feat/dataset-v5` branch. This doc is the exact sequence to
launch it. **Nothing has been run for real yet** — `--dry-run` and
`--mock-teacher` were used to prove the pipeline; no real API spend has
happened.

## 0. Before you start

- Confirm `Jarvis/.env` has `OPENROUTER_API_KEY` set (starts `sk-or-v1-`).
  Get one at https://openrouter.ai/keys if you don't have one.
- Confirm `NTFY_TOPIC` (and optionally `NTFY_SERVER`) are set in the same
  `.env` if you want phone/desktop push milestones — optional, the run
  works without it (messages just print to the console instead).
- Have ~$50-$90 of OpenRouter credit available (see the cost estimate below;
  `--cap` hard-stops the run if spend exceeds it).

## 1. Activate the venv

```powershell
cd C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data\training
..\Jarvis\.venv\Scripts\Activate.ps1        # or wherever your venv lives —
                                              # only stdlib is needed for this
                                              # pipeline, no extra installs
```

If you don't already have a working Python 3.11+ environment for this repo,
a bare `python` on PATH is enough — `training/` (this pipeline) uses only the
standard library plus what's already vendored under `Jarvis/`.

## 2. Sanity-check the plan first (no cost)

```powershell
cd training
python generate_v5.py --dry-run
```

This prints: whether the API key is present, the tool registry loading
cleanly (47 base + 3 extra screen tools + window_focus reused), the seed
counts per category (13,870 total, already banked — you do NOT need to
re-run `teacher/make_v5_seeds.py`), the concurrency plan, and an estimated
cost range. Fix anything it flags before continuing.

## 3. (Optional but recommended) re-run the smoke test yourself

```powershell
python generate_v5.py --mock-teacher --mock-limit 5
```

Zero real API calls — a mock provider deterministically drives each seed's
expected tool chain through the real simulator/dispatcher, gets graded
mechanically, and gets banked to `data/train_v5_mock*.jsonl` (never touches
the real `train_v5_big.jsonl` or the dataset backup folder). Should print
`SMOKE TEST GREEN`. This is the same thing already committed as evidence
(`data/train_v5_mock.jsonl`, `teacher/graded_v5_mock.jsonl`) — re-running it
just re-proves the pipeline still works on your machine before you spend
real money.

## 4. Launch the real run — THE ONE COMMAND

```powershell
python generate_v5.py
```

Defaults: 10 concurrent DeepSeek-V4-Flash workers + 10 concurrent
MiniMax-M3 workers running simultaneously, $90 main-leg budget cap, Opus
rescue capped separately at $40 (warned at $25). Override any of:

```powershell
python generate_v5.py --workers-deepseek 12 --workers-minimax 8 --cap 70
```

From here it is **fully unattended**: generate -> grade (mechanical +
LLM-verifier judge) -> bank -> `DATASET_V5_REPORT.md`, with ntfy pushes at
milestones. Expect several hours of wall-clock time given ~13,870 seeds
across 20 concurrent workers with multi-turn tool-call chains.

## 5. Pausing and resuming

- **Pause:** press `Ctrl+C` once in the terminal running `generate_v5.py`.
  It touches a PAUSE sentinel and waits (up to ~3 min) for in-flight tasks
  to finish cleanly before the workers exit — don't press it twice or force
  -kill the window, or you'll lose whatever task was mid-flight (it'll just
  redo that one seed on resume, which is harmless, but a clean pause is
  nicer).
- **Resume:** re-run the exact same command (`python generate_v5.py` with
  the same flags). There is no separate `--resume` flag — completed seeds
  are tracked per-shard in `teacher/progress/*_done.txt` and the trace files
  under `Jarvis/vault/traces/v5_*.jsonl`, so a re-run just picks up where it
  left off. The PAUSE sentinel is `training/teacher/PAUSE` — a clean Ctrl+C
  stop removes it automatically, but if the process was killed hard instead
  (window closed, task manager), delete that file by hand before resuming.

## 6. What the ntfy pushes mean

| Title | Meaning |
|---|---|
| `START` | Run launched, worker counts confirmed |
| `<category> reached its N-pass target` | One of the 6 categories hit its target pass count |
| `v5 dataset progress` | Every 1,000 total passes: running count, spend, elapsed |
| `v5 dataset STALL` | No grading progress in 20 minutes — check the terminal/logs (`teacher/shards_v5/*.log`) for a stuck worker or a credit issue |
| `opus rescue budget at $X` | Opus fallback spend crossed the $25 warn threshold (hard-stops at $40) |
| `v5 dataset ABORT` | Spend exceeded `--cap` — the run paused itself |
| `v5 dataset PAUSED` | You pressed Ctrl+C |
| `v5 dataset generation DONE` | Finished: total passes, spend, elapsed, whether banking succeeded |

## 7. Where results land

- `training/DATASET_V5_REPORT.md` — the final report: seed/pass matrix,
  per-teacher pass rates + spend (incl. Opus rescue), concurrency/wall-clock
  stats, guard stats, sha256s. Ends with **"DATA READY — training queue is
  a separate dispatch."**
- `training/data/train_v5_big.jsonl` — the banked dataset (v4 folded
  forward + new v5 passes, deduped).
- `training/data/train_v5_domain{A,B,C}.jsonl` — per-domain slices.
- `training/data/train_v5_big.manifest.json` — sha256s + full matrix.
- `training/data/train_v5_new_only.jsonl` — just the new v5 passes (no v4
  fold), useful for auditing what this run actually added.
- Backup copy of all of the above: `Desktop\jarvis_dataset_bank\`.
- Raw traces (gitignored, not committed): `Jarvis/vault/traces/v5_*.jsonl`.
- Full grading detail: `training/teacher/graded_v5.jsonl`.

## 8. After it's done

**Do not start training.** Per CLAUDE.md, the 30B-generalist-vs-3x8B-
specialist architecture decision and the actual QLoRA training queue are a
SEPARATE dispatch — this run only produces the data. Read
`DATASET_V5_REPORT.md`, confirm the pass matrix looks sane (each category x
domain x behavior cell populated, no teacher's pass rate wildly off), and
report back before anything else touches `training/configs/`,
`training/run_train_queue.py`, or the merge scripts.
