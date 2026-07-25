@echo off
REM Detached entrypoint for the Jarvis v5 training queue (Task Scheduler action).
REM
REM NOTE the --queue argument: the v4 launcher passes none, so it would run
REM configs/queue_v4.yaml and retrain v4. This one is explicit.
REM
REM Runs from the MAIN repo (that is where the venv, the queue runner and
REM queue_state_v5.json live); the v5 configs + data are staged into it by
REM chain_v5_train.py before this is ever invoked.
cd /d "C:\Users\NEILG\Desktop\Jarvis\training"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set HF_HUB_DISABLE_SYMLINKS=1
".venv\Scripts\python.exe" run_train_queue.py --queue configs/queue_v5.yaml >> "logs\queue_v5_orchestrator.log" 2>&1
