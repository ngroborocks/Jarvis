<#
.SYNOPSIS
    Rule #8 — OS-level layer (undo). Removes the deny-write ACL that
    lock_jarvis_folder.ps1 added, restoring normal write access for your user.

.DESCRIPTION
    Run this BEFORE you (Neil) edit the project manually, or before you let a
    Claude Code job intentionally update the Jarvis source. Pair with
    lock_jarvis_folder.ps1 after the session.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\tools\unlock_jarvis_folder.ps1
#>

$ErrorActionPreference = 'Stop'
$Target = 'C:\Users\NEILG\Desktop\Jarvis'
$User   = "$env:USERDOMAIN\$env:USERNAME"

if (-not (Test-Path -LiteralPath $Target)) {
    Write-Error "Protected folder not found: $Target"
    exit 1
}

Write-Host "Unlocking (removing deny ACE) '$Target' for '$User'..." -ForegroundColor Cyan

# Remove only the DENY entries for this user; leaves normal inherited ALLOW rules.
& icacls "$Target" /remove:d "$User" /T /C

if ($LASTEXITCODE -eq 0) {
    Write-Host "UNLOCKED. Write access restored for $User." -ForegroundColor Green
} else {
    Write-Error "icacls failed (exit $LASTEXITCODE)."
    exit $LASTEXITCODE
}
