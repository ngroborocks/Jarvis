# Milestone Watcher — operator notes

A standalone, **read-only** ntfy alerter for Jarvis batch/training runs. It imports
nothing from the batch harness and writes only two files (both gitignored):
`training/teacher/watch_state.json` and `training/teacher/milestone_watch.log`.
Run it in its own terminal next to a batch/training run.

## Launch

```powershell
# from C:\Users\NEILG\Desktop\Jarvis\training\teacher
$py = "..\..\Jarvis\.venv\Scripts\python.exe"   # any Python 3.11+ works (stdlib only)
& $py milestone_watch.py            # poll loop, checks every 60s (Ctrl+C to stop)
& $py milestone_watch.py --once     # single check then exit (also forces a credit check)
& $py milestone_watch.py --reset    # clear fired-alert state, then exit
```

On startup it sends one push so you know it's alive:
`👁 watcher online — current total: N/300`.

## Alerts (each fires once; idempotent across restarts via watch_state.json)

| Trigger | Title | Body (example) | Priority |
|---|---|---|---|
| graded PASS crosses 100/150/200/250 | `Milestone` | `🎯 172/300 graded traces — crossed 150.` | normal |
| graded PASS ≥ 300 | `Training gate` | `🚀 TRAINING GATE REACHED: 300/300 — the 30B run is unlocked.` | **high** |
| OpenRouter credit < $5 / $3 / $1 | `Credit low` | `⚠️ OpenRouter credit $2.40 left — below $3. Top up to avoid a mid-run 402 stall.` | normal (high at <$1) |
| a progress file idle >30 min while its leg is incomplete | `Stall` | `⚠️ possible stall: glm leg idle 34+ min at 87/150.` | **high** |

Notes on the logic:
- **Graded count** globs `graded_batch*.jsonl` and sums `result == "PASS"`. If both
  `graded_batchN.jsonl` and `graded_batchN_v2.jsonl` exist for the same batch, **only
  the `_v2` file is counted** (no double counting).
- **Credit** is checked at most every ~15 min (and on `--once`), via the OpenRouter
  credits endpoint using `OPENROUTER_API_KEY` from `Jarvis/.env`.
- **Stall** compares each `progress/<leg>_done.txt` against the active seed count (line
  count of the most recently modified `seed_tasks*.jsonl`). A leg is "incomplete" when
  `done < seed_count`. The alarm **re-arms** automatically once that progress file
  advances again.
- ntfy uses `NTFY_TOPIC` / `NTFY_SERVER` from `Jarvis/.env` (currently `jarvis-999`).
  Emoji live in the message body (UTF-8); titles are ASCII.

## `--reset`
Deletes `watch_state.json`, so every milestone/credit/stall alert is eligible to fire
again on the next run. Use it when starting a fresh batch you want fully re-announced,
or after topping up credit if you want the low-credit alerts re-armed.

## Tests
`python test_milestone_watch.py` — asserts the real-file count (95 PASS) and the
v2-preference rule, and simulates a milestone crossing + a stall using temp files
**outside the repo**, sending `[TEST]`-prefixed pushes. All green.
