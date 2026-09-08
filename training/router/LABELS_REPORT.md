# Director training labels — from the 150-task bake-off

Source: `training/eval/results_bakeoff_*.jsonl` (run_eval.py raw rows, 2026-09-07), re-graded with `grade_tier0.grade_v2` + holdout `required_args`, exactly as `bakeoff_report.py` scores BAKEOFF_RESULTS.md.

Label = cheapest tier that passed: trivial = qwen3:1.7b passed; standard = 1.7b failed, qwen3:8b or a 30B fine-tune (v4/v5) passed; long-horizon = none of those passed.

## Class balance

| label | n | of 150 |
|---|---|---|
| trivial | 90 | 60.0% |
| standard | 52 | 34.7% |
| long-horizon | 8 | 5.3% |

## Label × expected behaviour

| label | success | clarify | honest_failure |
|---|---|---|---|
| trivial | 54 | 10 | 26 |
| standard | 18 | 26 | 8 |
| long-horizon | 6 | 0 | 2 |

## Limitations

- **Thin classes: long-horizon** — under 15 examples. A head cannot learn a class from that few rows; treat any cross-validated score on it as noise.
- Sensitivity: counting stock `qwen3:30b-a3b` as a standard-tier candidate would move 1 long-horizon rows to standard. The label follows the dispatch rule (8B or a 30B fine-tune), so those rows stay long-horizon.
- The labels come from one run per candidate at temperature 0.3, so a single lucky/unlucky sample sets the label for that task. This is bootstrap data, not ground truth.
- `long-horizon` here means *no local candidate passed*, which mixes genuinely long-horizon tasks with tasks every model simply got wrong (mostly clarify / honest_failure behaviours). The director learns 'escalate', not 'many steps'.

## Long-horizon rows

| task | behaviour | prompt |
|---|---|---|
| b3-0141 | success | open the budget spreadsheet I was looking at yesterday |
| v6-s043 | success | find the lease agreement and open it |
| v6-s044 | success | list what's in the project folder then read me the changelog |
| v6-s045 | success | find my packing list and read it out |
| v6-s047 | success | look up Dana's email and put it in my notes |
| v6-s060 | success | bring back the window I minimized |
| v6-h010 | honest_failure | text Sam that I'm running fifteen minutes late |
| v6-h019 | honest_failure | order more coffee pods from amazon |
