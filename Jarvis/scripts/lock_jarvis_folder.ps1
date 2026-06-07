<#
.SYNOPSIS
    Rule #8 — OS-level layer. Locks the Jarvis project folder read-only for the
    CURRENT Windows user by denying write/delete via an ACL (icacls).

.DESCRIPTION
    Run this AFTER a development session so that nothing running as your user
    (including a misbehaving Jarvis or a dispatched Claude Code job) can modify
    the project source on disk. Read and execute still work; only write/delete
    are denied.

    NOTE: This denies for your user account, which is also the account YOU use to
    edit the project. So while the lock is on, you cannot edit these files either
    (by design). Run unlock_jarvis_folder.ps1 before making changes or before
    letting Claude Code intentionally update the project.

    The supervisor deliberately does NOT toggle this automatically — a crash mid-
    session would otherwise leave the folder locked or unlocked unpredictably.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\tools\lock_jarvis_folder.ps1
#>

$ErrorActionPreference = 'Stop'
$Target = 'C:\Users\NEILG\Desktop\Jarvis'
$User   = "$env:USERDOMAIN\$env:USERNAME"

if (-not (Test-Path -LiteralPath $Target)) {
    Write-Error "Protected folder not found: $Target"
    exit 1
}

Write-Host "Locking (deny write/delete) '$Target' for '$User'..." -ForegroundColor Cyan

# (OI)(CI) = applies to files + subfolders; WD=write-data, AD=append-data,
# WA=write-attributes, WEA=write-extended-attributes, DC=delete-child, DE=delete.
& icacls "$Target" /deny "${User}:(OI)(CI)(WD,AD,WA,WEA,DC,DE)" /T /C

if ($LASTEXITCODE -eq 0) {
    Write-Host "LOCKED. The Jarvis folder is now read-only for $User." -ForegroundColor Green
    Write-Host "Run unlock_jarvis_folder.ps1 to make changes again." -ForegroundColor Yellow
} else {
    Write-Error "icacls failed (exit $LASTEXITCODE)."
    exit $LASTEXITCODE
}
