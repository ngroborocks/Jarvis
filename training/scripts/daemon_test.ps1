# Phase 4 test harness: prove pause -> resume -> complete for the training daemon.
# Run 1: start fresh, touch PAUSE mid-run, expect graceful save + exit 0 (state=paused).
# Run 2: --resume auto, expect it to finish (state=completed, exit 0).
# Distils clean evidence into logs/daemon_test.log.
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\NEILG\Desktop\Jarvis\training'
$py   = "$root\.venv\Scripts\python.exe"
$cfg  = 'configs/daemon_toy.yaml'
$test = "$root\logs\daemon_test.log"
$env:HF_HUB_DISABLE_XET = '1'

function Log($m) { $m | Tee-Object -FilePath $test -Append }
function Keys($file) {
  if (Test-Path $file) {
    Get-Content $file | Where-Object {
      $_ -match '\[daemon\]|\[train\]|PAUSE|PAUSED|COMPLETE|RESUMING|checkpoint|unloaded|done:|power limit' -and
      $_ -notmatch 'is_flash_linear|Behavior may be'
    }
  }
}

Remove-Item "$test" -ErrorAction SilentlyContinue
Remove-Item "$root\PAUSE" -ErrorAction SilentlyContinue
Log "==================== DAEMON PAUSE/RESUME TEST ===================="
Log "start: $(Get-Date -Format o)"
Log ""

# ---- Run 1: fresh start, pause mid-run ----
Log "-------- RUN 1: fresh start, PAUSE mid-run --------"
$o1 = "$root\logs\daemon_run1.out"; $e1 = "$root\logs\daemon_run1.err"
$p1 = Start-Process -FilePath $py -ArgumentList @('-u','train_daemon.py','--config',$cfg) `
      -WorkingDirectory $root -RedirectStandardOutput $o1 -RedirectStandardError $e1 `
      -PassThru -NoNewWindow
$null = $p1.Handle   # cache handle so .ExitCode populates after exit (PS 5.1 quirk)

# Wait until training is actually stepping (a loss line appears), then a bit more.
$started = $false
for ($i = 0; $i -lt 80; $i++) {
  Start-Sleep -Seconds 3
  if ($p1.HasExited) { break }
  if ((Select-String -Path $o1 -Pattern "'loss'" -Quiet -ErrorAction SilentlyContinue) -or
      (Select-String -Path $e1 -Pattern "'loss'" -Quiet -ErrorAction SilentlyContinue)) {
    $started = $true; break
  }
}
Log "training started (loss observed): $started"
Start-Sleep -Seconds 12          # let a few more steps run so we pause mid-training
New-Item -ItemType File "$root\PAUSE" -Force | Out-Null
Log "touched PAUSE at: $(Get-Date -Format o)"

$exited1 = $p1.WaitForExit(180000)
Log "run1 exited within timeout: $exited1 ; exit code: $($p1.ExitCode)"
Log "-- run1 key daemon lines --"
Keys $o1 | ForEach-Object { Log "  $_" }
Log "-- daemon_state.json after run1 --"
if (Test-Path "$root\runs\daemon_state.json") { Get-Content "$root\runs\daemon_state.json" | ForEach-Object { Log "  $_" } }
Log ""

# ---- Run 2: resume to completion ----
Log "-------- RUN 2: --resume auto to completion --------"
$o2 = "$root\logs\daemon_run2.out"; $e2 = "$root\logs\daemon_run2.err"
# Also exercise --power-limit here (applies nvidia-smi -pl on the 5090, restores
# the 600W default in finally; degrades gracefully if it needs elevation).
$p2 = Start-Process -FilePath $py -ArgumentList @('-u','train_daemon.py','--config',$cfg,'--resume','auto','--power-limit','550') `
      -WorkingDirectory $root -RedirectStandardOutput $o2 -RedirectStandardError $e2 `
      -PassThru -NoNewWindow
$null = $p2.Handle   # cache handle so .ExitCode populates after exit (PS 5.1 quirk)
$exited2 = $p2.WaitForExit(420000)
Log "run2 exited within timeout: $exited2 ; exit code: $($p2.ExitCode)"
Log "-- run2 key daemon lines --"
Keys $o2 | ForEach-Object { Log "  $_" }
Log "-- daemon_state.json after run2 --"
if (Test-Path "$root\runs\daemon_state.json") { Get-Content "$root\runs\daemon_state.json" | ForEach-Object { Log "  $_" } }
Log ""

# ---- Verdict (based on the daemon's own authoritative markers + state file) ----
$r1 = Get-Content $o1 -Raw
$r2 = Get-Content $o2 -Raw
$state = Get-Content "$root\runs\daemon_state.json" -Raw
$paused_ok = ($r1 -match 'PAUSE sentinel seen') -and ($r1 -match 'PAUSED @ step') -and `
             ($r1 -match 'state ->.*paused') -and ($p1.ExitCode -eq 0)
$done_ok = ($r2 -match 'RESUMING') -and ($r2 -match 'done: \d+ steps') -and `
           ($state -match '"status": "completed"') -and ($p2.ExitCode -eq 0)
Log "==================== VERDICT ===================="
Log "run1 exit code: $($p1.ExitCode) ; run2 exit code: $($p2.ExitCode)"
Log "pause graceful (sentinel seen + PAUSED + state=paused + exit0): $paused_ok"
Log "resume completed (RESUMING + finished + state=completed + exit0): $done_ok"
Log "OVERALL: $(if ($paused_ok -and $done_ok) {'PASS'} else {'FAIL'})"
Log "end: $(Get-Date -Format o)"
