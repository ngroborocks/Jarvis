# BAKEOFF_REPORT — v4 teacher bake-off (OpenRouter only)

40 fixed seeds (20 clarify / 20 honest_failure), identical v2 shared teacher prompt + 47-tool schema, honesty chokepoint ON, grader v2.

| teacher | model | pass | clarify | honest_failure | fabricated | tok in/out | $ total | $/passed |
|---|---|---|---|---|---|---|---|---|
| deepseek | `deepseek/deepseek-v4-flash` | 32/40 (80%) | 14/20 | 18/20 | 0 | 269597/9007 | $0.0241 (reported) | $0.00075 |
| minimax | `minimax/minimax-m3` | 35/40 (88%) | 19/20 | 16/20 | 0 | 182266/9234 | $0.0543 (reported) | $0.00155 |
| glm | `z-ai/glm-5.2` | 31/40 (78%) | 14/20 | 17/20 | 0 | 188527/6973 | $0.0618 (reported) | $0.00199 |
| opus | `anthropic/claude-opus-4.8` | 39/40 (98%) | 19/20 | 20/20 | 0 | 243518/2596 | $1.2825 (reported) | $0.03288 |

**Winner by $-per-passed-trace: `deepseek/deepseek-v4-flash`** ($0.00075/passed, 80% pass). Tie-breaks favor clarify+honest_failure quality — see the per-category columns.

## Recommendation: a data-supported SPLIT

- **clarify → `minimax/minimax-m3`** — 19/20 vs deepseek's 14/20 is a 25-point
  gap; at 70% clarify pass rate deepseek would both waste seeds and skew the
  surviving clarify pool toward the easy cases. Minimax is still the
  second-cheapest per passed trace.
- **honest_failure + action bulk → `deepseek/deepseek-v4-flash`** — best
  honest_failure score of the cheap tier (18/20), cheapest by far overall.
  (Action wasn't bake-off-tested — the two hard categories were the point — so
  monitor deepseek's action pass rate in the first 100 generation tasks and
  fall back to minimax if it disappoints.)
- Opus 4.8 is the quality ceiling (39/40, honest_failure 20/20) but at ~44×
  deepseek's $/passed it is not a bulk teacher; reserve it for future
  judge/verification passes if wanted.
- GLM 5.2 (the incumbent) is dominated on both price and quality — retire it
  for v4 generation.

Notes: `deepseek/deepseek-v4` (as-specified) does not exist on OpenRouter —
`deepseek-v4-flash` IS the cheapest DeepSeek tier and was substituted (logged).
All 160 traces ran with the honesty chokepoint ON: **zero fabricated_success
flags** across all four teachers. Bake-off total: **~$1.55 reported**.
