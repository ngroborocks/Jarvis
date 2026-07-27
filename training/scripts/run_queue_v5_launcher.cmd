@echo off
REM Detached entrypoint for the Jarvis v5 training queue.
REM
REM This is the ONE documented launch command for v5. It is the action behind
REM Task Scheduler task JarvisTrainQueueV5 and the fallback used by
REM resume_training.py when that task is not registered.
REM
REM NOTE the --queue argument. Without it run_train_queue.py defaults to
REM configs/queue_v4.yaml, whose jobs are all completed, so it would exit in
REM ~30 seconds having trained nothing -- exactly the symptom that made
REM RESUME-V5-CHAIN.bat look like it "resumed" while v5 stayed paused.
REM
REM A copy of this file also lives in the jarvis-v5-data worktree at
REM training\scripts\. This one is authoritative for LAUNCHING, because the
REM Task Scheduler action, the venv and run_train_queue.py all live here in the
REM main repo. Keep the two in sync.
REM
REM The orchestrator resumes on its own: a job whose state is "running" is
REM handed --resume auto, which continues from the newest checkpoint rather than
REM restarting at step 0.
cd /d "C:\Users\NEILG\Desktop\Jarvis\training"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set HF_HUB_DISABLE_SYMLINKS=1
".venv\Scripts\python.exe" run_train_queue.py --queue configs/queue_v5.yaml >> "logs\queue_v5_orchestrator.log" 2>&1
