@echo off
title Jarvis - RESUME V5 CHAIN
setlocal
set WT=C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data\training
set MAIN=C:\Users\NEILG\Desktop\Jarvis\training
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set HF_HUB_DISABLE_SYMLINKS=1

echo.
echo  ============================================================
echo   RESUME the v5 chain - clears all three pause sentinels,
echo   then re-arms whichever stage the chain is actually at:
echo     training mid-queue  -^> v4 resume path (--resume auto,
echo                            continues from the last checkpoint)
echo     generation done     -^> re-arms the watcher in a new window
echo     generation unfinished -^> prints the relaunch command
echo                            (generation is never auto-restarted;
echo                             it spends real money)
echo   Safe to double-click at any time.
echo  ============================================================
echo.

REM Clear the sentinels from cmd FIRST, so a resume works even if python is
REM broken. Deleting a sentinel that isn't there is not an error.
if exist "%WT%\teacher\PAUSE" (
  del /f /q "%WT%\teacher\PAUSE" && echo  [ok] cleared generation sentinel
)
if exist "%WT%\chain_v5_train.PAUSE" (
  del /f /q "%WT%\chain_v5_train.PAUSE" && echo  [ok] cleared watcher sentinel
)
if exist "%MAIN%\PAUSE" (
  del /f /q "%MAIN%\PAUSE" && echo  [ok] cleared training sentinel
)
echo.

if exist "%MAIN%\.venv\Scripts\python.exe" (
  "%MAIN%\.venv\Scripts\python.exe" "%WT%\chain_v5_switch.py" --resume
) else (
  python "%WT%\chain_v5_switch.py" --resume
)

echo.
echo  Watch progress:
echo    generation : %WT%\teacher\shards_v5\*.log
echo    training   : %MAIN%\logs\queue_v5_orchestrator.log
echo                 %MAIN%\logs\8b-domainA-v5.log  (etc)
echo.
pause
endlocal
