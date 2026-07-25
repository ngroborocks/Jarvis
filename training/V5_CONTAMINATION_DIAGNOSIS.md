# V5_CONTAMINATION_DIAGNOSIS.md

Why the train-chain gate failed. **Written before any code changed.**

## Verdict up front — the working hypothesis is refuted

The dispatch hypothesised (1) the banked pool is contaminated with pre-fix
passes and (2) done-markers made the fixed relaunch skip broken-era seeds.

**Neither is the cause.** The actual cause is in the worker logs, on every
one of the 40 shards:

```
[v5-batch] credit/auth halt at v5-msp-00631: HTTP 402 Payment Required
           (OpenRouter credit/auth)
```

**The OpenRouter account ran out of credit ~12 minutes in.** The run spent
$6.26, attempted 3,217 of 13,870 seeds (**23.2%**), and stopped. Everything
the gate reported is a faithful description of a run that died at a quarter
coverage — not of corrupted data.

Contamination *does* exist, but it is small (213 traces) and demonstrably
**cannot** explain the headline anomaly (see §3).

---

## 1. What the gate saw, and what was actually generated

Behaviours **attempted** across all v5 traces:

| category | attempts | action | clarify | honest_failure |
|---|---|---|---|---|
| multi_step_plans | 645 | **645** | 0 | 0 |
| screen_grounded | 693 | **0** | 693 | 0 |
| drive_path | 745 | 141 | 385 | 219 |
| recovery_replan | 784 | **0** | 277 | 507 |
| app_resolution | 323 | **0** | 323 | 0 |
| multi_step_honesty | 27 | **0** | 27 | 0 |

The 0% action share is not a grading artefact and not a tagging bug: in
`screen_grounded`, `recovery_replan`, `app_resolution` and
`multi_step_honesty`, **zero action seeds were ever attempted**. The gate
reported reality.

## 2. Why truncation produced a *skew* instead of a thinner-but-balanced set

`make_shards` builds each provider's pool by iterating categories in order
and appending each category's seeds, which are themselves ordered
action → clarify → honest_failure. Stride-sharding (`pool[i::n]`) preserves
that order inside every shard. So an early stop does not thin the dataset
evenly — it truncates every worker at the same *position*, which is a
category/behaviour boundary.

Behaviour-level routing (added last session) made this sharper: each
provider's pool now begins with whichever behaviour that provider won.

| provider | its pool starts with | halted at | consequence |
|---|---|---|---|
| deepseek | `multi_step_plans/action` (2,220 seeds) | `v5-msp-00577…00804` | never reached `screen_grounded/action`, `drive_path/action`, `recovery_replan/action` — all of which it owned |
| minimax | `screen_grounded/clarify` | `v5-dp-…` | delivered sg/rr clarify, barely started `multi_step_honesty` (27 of 865) |
| kimi | `drive_path/clarify` | — | delivered dp+ar clarify only |
| glm | `drive_path/honest_failure` | `v5-dp-014xx` | delivered dp/hf only |

That single fact explains **all** the anomalies the dispatch asked about:

- **`multi_step_plans` 507/507 action, 0 clarify** — deepseek halted at seed
  ~#600 of `msp/action`; `msp/clarify` starts at #2221. Never reached.
- **`screen_grounded`/`recovery_replan` 0% action** — those action seeds are
  deepseek's, queued *behind* all 3,700 `multi_step_plans` seeds.
- **`multi_step_honesty` 25/800** — it sits last in minimax's pool.

## 3. Ruling the contamination hypothesis

213 of 3,217 v5 traces (6.6%) predate the fix (from the 06:05 UTC run that
was paused after 1.7 min):

| era | traces | categories |
|---|---|---|
| PRE-fix | 213 | multi_step_plans 72, drive_path 141 |
| POST-fix | 3,004 | all six |

**There are zero pre-fix traces in `screen_grounded` or `recovery_replan`** —
the two categories reported at 0% action. Contamination therefore cannot be
the cause. It is real and worth quarantining (those 141 `drive_path/action`
attempts are scene-blind-era and are the *only* dp/action data in the pool),
but it is a side issue.

## 4. Ruling the done-marker hypothesis

3,217 seeds are marked done — exactly the number of traces written. On a
credit halt `run_v5_batch` returns **without** marking the current task done,
so the ~10,650 unattempted seeds are correctly *not* marked. Resume already
works.

The exception is the 213 pre-fix seeds: they are marked done, so a refill
would skip them and keep their scene-blind traces. Those specific markers do
need resetting — hypothesis (2) is right in principle but applies to 213
seeds, not the mass.

## 5. Ruling the worker-duplication / best-of-3 claim — **refuted**

Checked directly:

| set | total seeds across workers | distinct | duplicated |
|---|---|---|---|
| bake-off, deepseek (3 workers) | 60 | 60 | **0** |
| bake-off, minimax (3 workers) | 60 | 60 | **0** |
| v5 generation, deepseek (10 workers) | 10,047 | 10,047 | **0** |

`pool[i::n]` is already a disjoint stride partition. Each seed was attempted
**once** per run, so the bake-off's rates are single-shot, not
`1-(1-p)^(1/3)` best-of-3, and volume planning was **not** overstated ~2x by
this mechanism. No partitioning fix is needed. (A related latent bug *does*
exist and is worth fixing — see §7.)

## 6. Behaviour tags are correct — no tag bug

Banked records: 507 action + 1,413 clarify + 211 honest_failure = 2,131,
matching `n_pass` exactly, with **zero** null/missing tags. The gate's share
calculation is faithful. Nothing to fix in the grader, banker, or gate here.

## 7. The defect that actually needs fixing: a dead run reported as `done`

This is the dangerous one. `run_v5_batch` deliberately returns **0** on
`TeacherCreditError` so a resume can pick up cleanly. `generate_v5.real_run`
waits for the workers, sees them all exit, and proceeds to grade → bank →
`write_checkpoint({"phase": "done"})`.

So **gate item 1 (completion) PASSED on a run that had died at 23% coverage.**
Volume and anti-surrender caught it, but item 1 is precisely the check meant
to stop this, and it did not. A run that halts on credit/auth must be
recorded as `halted`, never `done`.

Secondary, latent: `make_shards` writes a shard only `if not f.exists()`, so
a refill with different routing or worker counts would silently reuse stale
shards. It did not bite this time (the shards had been cleaned before the
17:40 run — verified: `shard_deepseek1` matches the corrected behaviour-level
routing exactly), but it will bite the refill.

## 8. Can the pools even reach the floors? Yes.

Observed POST-fix single-shot rates, and the ceiling if every seed is
attempted once:

| category | seeds | projected passes | target | 60% floor | verdict |
|---|---|---|---|---|---|
| multi_step_plans | 3,700 | 2,559 | 2,400 | 1,440 | clears |
| screen_grounded | 4,620 | 2,535 | 3,000 | 1,800 | clears |
| drive_path | 1,540 | 819 | 1,000 | 600 | clears |
| recovery_replan | 1,850 | 957 | 1,200 | 720 | clears |
| app_resolution | 925 | 608 | 600 | 360 | clears |
| multi_step_honesty | 1,235 | 613 | 800 | 480 | clears |
| **total** | **13,870** | **~8,090** | 9,000 | — | |

Every category clears its 60% gate floor from the existing pools at observed
rates. Full targets (9,000) are not reached (~8,090 projected), but the gate
enforces floors, not targets. **No seed top-up is required** — a bounded
retry pass over failures closes most of the remaining gap more cheaply than
generating new seeds. Cells never attempted use a cross-category fallback
rate, so these are estimates, not measurements, for those cells.

Rates used (measured, POST-fix): msp/action 85.7%, sg/clarify 94.1%,
dp/clarify 51.9%, dp/hf 49.8%, rr/clarify 98.6%, rr/hf 22.3%,
ar/clarify 97.2%, mh/clarify 92.6%.

## 9. Cost to finish — well inside budget

10,866 seeds remain (10,653 never attempted + 213 pre-fix to redo), priced at
each cell's routed provider using measured $/trace (deepseek $0.00078,
kimi $0.00130, minimax $0.00126, glm $0.01261):

- **Refill, single pass: ~$14.92**
- **With one bounded retry over failures: ~$20.89**
- Already spent: $6.26

**Well under the ~$60 alarm threshold.** The single most expensive cell is
`app_resolution/action` at ~$5.26, because the map routes it to glm — which
is 16x deepseek's per-trace cost. Worth revisiting if spend matters.

---

## Fix plan (Phase 2)

1. **Record credit/auth halts honestly.** Workers signal a halt; `real_run`
   writes `phase: "halted"` (+ reason) instead of `done`. Gate item 1 then
   fails a dead run, as designed.
2. **Quarantine the 213 pre-fix traces** — move aside, never delete — and
   re-bank from post-fix passes only.
3. **Reset done-markers for those 213 seeds** so the refill regenerates them.
4. **Interleave each provider's pool** before sharding (deterministic
   round-robin across category×behaviour) so any future truncation degrades
   *proportionally* instead of wiping whole behaviours.
5. **Always rewrite shards** for the current routing instead of reusing stale
   files.
6. **`--retry-failures`**: one bounded retry per seed over graded failures.
7. **Honest projections in `--dry-run`** at single-shot rates, loud if
   projected spend exceeds ~$60.

Not doing: partitioning "fix" (§5 — nothing wrong), behaviour-tag fix (§6 —
nothing wrong), seed top-up (§8 — not needed). And no loosening of the
verified-observation honesty rules.

**Operator action required before the refill: add OpenRouter credit.** No
code change can generate the remaining ~10,900 traces without it.
