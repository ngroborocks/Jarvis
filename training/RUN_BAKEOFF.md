# RUN_BAKEOFF.md — operator sequence for the v5 teacher bake-off

Answers: which API model generates the best v5 training data, PER CATEGORY?
Every candidate runs the identical 20-seeds/category sample through the
identical harness `generate_v5.py` uses in production, so the comparison is
meaningful. Built and mock-proven on `feat/teacher-bakeoff-v5` (branched off
`feat/dataset-v5`) — **nothing has been run for real yet**.

## 0. Before you start

- `Jarvis/.env` needs `OPENROUTER_API_KEY` (same key the main v5 pipeline
  uses).
- ~$20-$30 of OpenRouter credit (hard cap `--cap 20`, warns at 60% = $12).
  Opus is a separate, optional, separately-capped $10 reference run — off by
  default, see below.
- The bake-off seeds are already drawn and committed
  (`training/teacher/bakeoff_seeds/*.jsonl`, 20/category, stratified across
  all 3 behaviors and whatever domains that category spans) — you do NOT
  need to re-run `teacher/draw_bakeoff_seeds.py` unless you want a fresh
  sample.

## 1. Sanity-check the plan first (no cost)

```powershell
cd training/teacher
python run_bakeoff.py --dry-run
```

Prints the API key status, the 5 default candidates and their OpenRouter
model ids (minimax-m3, deepseek-v4-flash, glm-5.2, kimi-k2.7-code,
qwen3.7-plus — see `config.py` for the pricing/substitution notes), and a
per-candidate cost estimate.

## 2. (Optional) re-run the smoke test yourself

```powershell
python run_bakeoff.py --mock-teacher --mock-limit 2
```

Zero real API calls. Already proven and committed as evidence
(`teacher/graded_bakeoff_mock.jsonl`, and `BAKEOFF_V5_REPORT.md` gets
regenerated with a `(MOCK)` tag if you run this — the real run overwrites it
without that tag). Note: every mock candidate uses the identical
deterministic mock model, so the mock report's "winner" is meaningless
(ties always go to whichever candidate is listed first) — it's there to
prove the pipeline plumbing works, not to preview real results.

## 3. Run the real bake-off

```powershell
python run_bakeoff.py
```

Defaults: the 5 candidates above, 3 concurrent workers each, $20 total cap
(warn at $12). Add Opus as a rescue-tier reference point if you want one
(separately capped at $10, does not count against `--cap`):

```powershell
python run_bakeoff.py --include-opus
```

Unattended: generate -> grade (mechanical + LLM-verifier judge) -> score ->
report, with ntfy pushes. Expect well under an hour — this is 120 seeds per
candidate (600 total, or 720 with `--include-opus`), not the ~14k-seed main
run.

## 4. Pausing and resuming

Same mechanics as the main pipeline: `Ctrl+C` once touches the PAUSE
sentinel and waits for in-flight tasks to finish before exiting; re-running
`python run_bakeoff.py` with the same flags picks up where it left off via
the per-shard progress files. Note the PAUSE sentinel
(`training/teacher/PAUSE`) is SHARED with `generate_v5.py` — don't run the
bake-off and the main pipeline at the same time, pausing one pauses both.
A stale sentinel left over from a hard-killed prior run is now
auto-cleared with a warning at the start of every invocation, so you don't
need to check for it by hand.

## 5. What the ntfy pushes mean

| Title | Meaning |
|---|---|
| `START` | Bake-off launched, candidate + worker counts confirmed |
| `v5 bake-off` (halfway) | ~50% of all candidate x seed attempts graded |
| `v5 bake-off` (warn threshold) | Main-candidate spend crossed 60% of `--cap` |
| `v5 bake-off ABORT` | Spend exceeded `--cap` — paused itself |
| `v5 bake-off PAUSED` | You pressed Ctrl+C |
| `v5 bake-off DONE` | Finished: traces graded, total spend, provider-map written |
| `v5 bake-off READY` | Final signal: the report + provider map are ready to read |

## 6. Reading the report

`training/teacher/BAKEOFF_V5_REPORT.md`:
- **Verdict** section: one line per category — winning candidate, its pass
  rate, its $/pass. This is the quick read.
- **Full matrix**: every (candidate, category) cell with n/pass/rate/$-per-
  pass/median latency AND a per-behavior breakdown (action/clarify/
  honest_failure) — a candidate can ace `action` and flub `clarify` inside
  the same category, which the one-line verdict alone would hide, so check
  the matrix before trusting a close call.
- Winner = highest pass rate; ties break on lowest $/pass.

`training/teacher/bakeoff_provider_map.json` — the machine-readable
`{category: winning_provider_key}` the relaunch command below consumes.

## 7. Applying the winners

The bake-off **never** changes `generate_v5.py`'s in-code default
`CATEGORY_PROVIDER` — applying the winners is your call, at relaunch:

```powershell
cd training
python generate_v5.py --provider-map teacher/bakeoff_provider_map.json
```

This overrides only the categories the map mentions (uncovered categories
keep their default provider) and works with any candidate, not just the
original deepseek/minimax pair — `--workers-per-provider` (default 10)
sizes the worker pool for whichever new provider(s) the map introduces;
`--workers-deepseek`/`--workers-minimax` still control those two
specifically. Run `python generate_v5.py --dry-run --provider-map
teacher/bakeoff_provider_map.json` first to confirm the effective
assignment and cost estimate before committing to the real run.

## 8. After it's done

Same stop line as the main pipeline: this only tells you which teacher to
use per category. It doesn't launch anything by itself, and it definitely
doesn't start training — read the report, decide whether to relaunch
`generate_v5.py` with the winners applied, and go from there.
