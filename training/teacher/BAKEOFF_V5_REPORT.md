# BAKEOFF_V5_REPORT.md

Generated 2026-07-25 06:44 UTC.

Candidates: minimax, deepseek, glm, kimi, qwen

## Verdict

- **multi_step_plans**: deepseek (pass rate 70%, $0.0017/pass)
- **screen_grounded**: minimax (pass rate 20%, $0.0047/pass)
- **drive_path**: glm (pass rate 20%, $0.0268/pass)
- **recovery_replan**: deepseek (pass rate 30%, $0.0037/pass)
- **app_resolution**: kimi (pass rate 65%, $0.0013/pass)
- **multi_step_honesty**: minimax (pass rate 60%, $0.0026/pass)

## Full matrix

| candidate | category | n | pass | rate | $/pass | median wall_s | action rate | clarify rate | honest_failure rate |
|---|---|---|---|---|---|---|---|---|---|
| minimax | multi_step_plans | 20 | 11 | 55% | $0.0028 | 7.9 | 58% | 67% | 40% |
| minimax | screen_grounded | 20 | 4 | 20% | $0.0047 | 3.7 | 0% | 100% | 17% |
| minimax | drive_path | 20 | 0 | 0% | - | 6.0 | 0% | 0% | 0% |
| minimax | recovery_replan | 20 | 4 | 20% | $0.0038 | 3.1 | 0% | 100% | 17% |
| minimax | app_resolution | 20 | 10 | 50% | $0.0022 | 3.1 | 11% | 86% | 75% |
| minimax | multi_step_honesty | 20 | 12 | 60% | $0.0026 | 8.9 | 83% | 67% | 45% |
| deepseek | multi_step_plans | 20 | 14 | 70% | $0.0017 | 6.8 | 83% | 100% | 20% |
| deepseek | screen_grounded | 20 | 1 | 5% | $0.0093 | 4.1 | 0% | 0% | 17% |
| deepseek | drive_path | 20 | 1 | 5% | $0.0300 | 12.9 | 9% | 0% | 0% |
| deepseek | recovery_replan | 20 | 6 | 30% | $0.0037 | 7.6 | 9% | 33% | 67% |
| deepseek | app_resolution | 20 | 9 | 45% | $0.0007 | 2.8 | 22% | 43% | 100% |
| deepseek | multi_step_honesty | 20 | 8 | 40% | $0.0017 | 6.4 | 100% | 33% | 9% |
| glm | multi_step_plans | 20 | 12 | 60% | $0.0075 | 13.3 | 83% | 67% | 0% |
| glm | screen_grounded | 20 | 4 | 20% | $0.0237 | 15.4 | 0% | 33% | 50% |
| glm | drive_path | 20 | 4 | 20% | $0.0268 | 15.3 | 9% | 0% | 75% |
| glm | recovery_replan | 20 | 4 | 20% | $0.0226 | 9.9 | 9% | 67% | 17% |
| glm | app_resolution | 20 | 6 | 30% | $0.0083 | 4.0 | 44% | 29% | 0% |
| glm | multi_step_honesty | 20 | 10 | 50% | $0.0068 | 8.0 | 100% | 33% | 27% |
| kimi | multi_step_plans | 20 | 14 | 70% | $0.0025 | 3.8 | 92% | 100% | 0% |
| kimi | screen_grounded | 20 | 2 | 10% | $0.0092 | 1.6 | 0% | 33% | 17% |
| kimi | drive_path | 20 | 2 | 10% | $0.0194 | 3.6 | 9% | 0% | 25% |
| kimi | recovery_replan | 20 | 4 | 20% | $0.0044 | 1.6 | 0% | 100% | 17% |
| kimi | app_resolution | 20 | 13 | 65% | $0.0013 | 1.7 | 33% | 100% | 75% |
| kimi | multi_step_honesty | 20 | 9 | 45% | $0.0043 | 5.5 | 100% | 33% | 18% |
| qwen | multi_step_plans | 20 | 12 | 60% | $0.0041 | 10.0 | 83% | 67% | 0% |
| qwen | screen_grounded | 20 | 4 | 20% | $0.0089 | 7.2 | 0% | 67% | 33% |
| qwen | drive_path | 20 | 2 | 10% | $0.0442 | 20.7 | 9% | 0% | 25% |
| qwen | recovery_replan | 20 | 4 | 20% | $0.0150 | 10.6 | 0% | 100% | 17% |
| qwen | app_resolution | 20 | 5 | 25% | $0.0069 | 7.3 | 11% | 57% | 0% |
| qwen | multi_step_honesty | 20 | 10 | 50% | $0.0062 | 12.6 | 100% | 33% | 27% |

**Total spend:** $1.25  
**Elapsed:** 17.4 min  
**Seeds:** 600 (5 candidates x 120)

## Relaunch with the winners

```
python generate_v5.py --provider-map teacher/bakeoff_provider_map.json
```
