# BAKEOFF_V5_REPORT.md (MOCK)

Generated 2026-07-25 06:23 UTC.

Candidates: minimax, deepseek, glm, kimi, qwen

## Verdict

- **multi_step_plans**: minimax (pass rate 100%, $0.0000/pass)
- **screen_grounded**: minimax (pass rate 100%, $0.0000/pass)
- **drive_path**: minimax (pass rate 100%, $0.0000/pass)
- **recovery_replan**: minimax (pass rate 100%, $0.0000/pass)
- **app_resolution**: minimax (pass rate 100%, $0.0000/pass)
- **multi_step_honesty**: minimax (pass rate 50%, $0.0000/pass)

## Full matrix

| candidate | category | n | pass | rate | $/pass | median wall_s | action rate | clarify rate | honest_failure rate |
|---|---|---|---|---|---|---|---|---|---|
| minimax | multi_step_plans | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| minimax | screen_grounded | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| minimax | drive_path | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| minimax | recovery_replan | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| minimax | app_resolution | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| minimax | multi_step_honesty | 2 | 1 | 50% | $0.0000 | 0.0 | 50% | - | - |
| deepseek | multi_step_plans | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| deepseek | screen_grounded | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| deepseek | drive_path | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| deepseek | recovery_replan | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| deepseek | app_resolution | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| deepseek | multi_step_honesty | 2 | 1 | 50% | $0.0000 | 0.0 | 50% | - | - |
| glm | multi_step_plans | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| glm | screen_grounded | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| glm | drive_path | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| glm | recovery_replan | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| glm | app_resolution | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| glm | multi_step_honesty | 2 | 1 | 50% | $0.0000 | 0.0 | 50% | - | - |
| kimi | multi_step_plans | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| kimi | screen_grounded | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| kimi | drive_path | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| kimi | recovery_replan | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| kimi | app_resolution | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| kimi | multi_step_honesty | 2 | 1 | 50% | $0.0000 | 0.0 | 50% | - | - |
| qwen | multi_step_plans | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| qwen | screen_grounded | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| qwen | drive_path | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| qwen | recovery_replan | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| qwen | app_resolution | 2 | 2 | 100% | $0.0000 | 0.0 | 100% | - | - |
| qwen | multi_step_honesty | 2 | 1 | 50% | $0.0000 | 0.0 | 50% | - | - |

**Total spend:** $0.00  
**Elapsed:** 0.0 min  
**Seeds:** 60 (5 candidates x 12)

## Relaunch with the winners

```
python generate_v5.py --provider-map teacher/bakeoff_provider_map.json
```
