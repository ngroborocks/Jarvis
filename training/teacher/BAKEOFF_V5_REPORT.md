# BAKEOFF_V5_REPORT.md

Generated 2026-07-25 07:29 UTC.

Candidates: minimax, deepseek, glm, kimi

## Verdict

- **screen_grounded**: deepseek (pass rate 65%, $0.0035/pass)
- **drive_path**: deepseek (pass rate 60%, $0.0025/pass)
- **recovery_replan**: glm (pass rate 55%, $0.0103/pass)

## Full matrix

| candidate | category | n | pass | rate | $/pass | median wall_s | action rate | clarify rate | honest_failure rate |
|---|---|---|---|---|---|---|---|---|---|
| minimax | screen_grounded | 20 | 7 | 35% | $0.0052 | 6.2 | 27% | 100% | 17% |
| minimax | drive_path | 20 | 4 | 20% | $0.0101 | 6.9 | 18% | 40% | 0% |
| minimax | recovery_replan | 20 | 9 | 45% | $0.0033 | 6.0 | 27% | 100% | 50% |
| deepseek | screen_grounded | 20 | 13 | 65% | $0.0035 | 9.3 | 73% | 67% | 50% |
| deepseek | drive_path | 20 | 12 | 60% | $0.0025 | 9.1 | 100% | 0% | 25% |
| deepseek | recovery_replan | 20 | 9 | 45% | $0.0035 | 7.6 | 64% | 33% | 17% |
| glm | screen_grounded | 20 | 12 | 60% | $0.0093 | 10.5 | 55% | 100% | 50% |
| glm | drive_path | 20 | 9 | 45% | $0.0175 | 13.4 | 45% | 0% | 100% |
| glm | recovery_replan | 20 | 11 | 55% | $0.0103 | 12.2 | 55% | 100% | 33% |
| kimi | screen_grounded | 20 | 5 | 25% | $0.0072 | 3.2 | 9% | 100% | 17% |
| kimi | drive_path | 20 | 11 | 55% | $0.0052 | 6.1 | 73% | 60% | 0% |
| kimi | recovery_replan | 20 | 8 | 40% | $0.0041 | 3.7 | 27% | 100% | 33% |

**Total spend:** $0.72  
**Elapsed:** 9.5 min  
**Seeds:** 240 (4 candidates x 60)

## Relaunch with the winners

```
python generate_v5.py --provider-map teacher/bakeoff_provider_map.json
```
