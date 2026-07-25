@echo off
title Jarvis - PAUSE V5 CHAIN (graceful, any stage)
setlocal
set WT=C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data\training
set MAIN=C:\Users\NEILG\Desktop\Jarvis\training
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

echo.
echo  ============================================================
echo   GRACEFUL PAUSE of the WHOLE v5 chain.
echo   Safe to double-click at any time - if nothing is running
echo   this is a harmless no-op.
echo.
echo   Stops whichever stage is live:
echo     generation - in-flight task finishes, then checkpoints
echo     watcher    - exits WITHOUT starting training
echo     training   - current step finishes, full checkpoint saved
echo.
echo   Nothing is killed. Nothing is lost. A training pause can
echo   take several minutes (one 30B step ~37s + checkpoint write).
echo   LEAVE THIS WINDOW OPEN until it prints the summary.
echo  ============================================================
echo.

REM Write the sentinels from cmd FIRST, so the pause lands even if the venv or
REM python is broken. Same belt-and-braces pattern as v4's PAUSE-TRAINING.bat.
if not exist "%WT%\teacher" mkdir "%WT%\teacher" >nul 2>&1
echo v5 chain pause %DATE% %TIME% > "%WT%\teacher\PAUSE"
echo v5 chain pause %DATE% %TIME% > "%WT%\chain_v5_train.PAUSE"
if exist "%MAIN%" echo v5 chain pause %DATE% %TIME% > "%MAIN%\PAUSE"

set OK=1
if not exist "%WT%\teacher\PAUSE" set OK=0
if not exist "%WT%\chain_v5_train.PAUSE" set OK=0
if "%OK%"=="1" (
  echo  [ok] generation + watcher sentinels written
) else (
  echo  [!!] COULD NOT WRITE A SENTINEL - check that %WT% is writable.
)
if exist "%MAIN%\PAUSE" (
  echo  [ok] training sentinel written -^> %MAIN%\PAUSE
) else (
  echo  [--] training sentinel not written ^(main repo not present?^)
)
echo.

REM Report what that actually caught. Prefer the training venv; fall back to
REM whatever python is on PATH so the summary still prints.
if exist "%MAIN%\.venv\Scripts\python.exe" (
  "%MAIN%\.venv\Scripts\python.exe" "%WT%\chain_v5_switch.py" --pause
) else (
  python "%WT%\chain_v5_switch.py" --pause
)

echo.
pause
endlocal
