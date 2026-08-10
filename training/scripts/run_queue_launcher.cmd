@echo off
REM Detached entrypoint for the Jarvis v4 training queue (Task Scheduler action).
REM Runs the orchestrator under the training venv with UTF-8 + HF symlink-free
REM caching, appending all orchestrator stdout to a rolling log. The orchestrator
REM itself detects an in-progress job and resumes from its last checkpoint.
cd /d "C:\Users\NEILG\Desktop\Jarvis\training"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set HF_HUB_DISABLE_SYMLINKS=1
".venv\Scripts\python.exe" run_train_queue.py >> "logs\queue_v4_orchestrator.log" 2>&1
