# run_me.ps1 - one-step setup + launch for Jarvis (Windows).
#
#   powershell -ExecutionPolicy Bypass -File run_me.ps1
#
# Safe to run every time: it only installs what is missing, then starts Jarvis.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$App  = Join-Path $Root "Jarvis"
$Venv = Join-Path $App ".venv"
$Py   = Join-Path $Venv "Scripts\python.exe"

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Fail($msg) { Write-Host "`n[x] $msg" -ForegroundColor Red; exit 1 }

# 1. Python 3.11 (the voice stack does not support 3.13+)
Step "Checking Python 3.11"
if (-not (Test-Path $Py)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.11 -m venv $Venv
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $ver = & python -c "import sys; print('%d.%d' % sys.version_info[:2])"
        if ($ver -ne "3.11" -and $ver -ne "3.12") { Fail "Python $ver found; install Python 3.11 from python.org." }
        & python -m venv $Venv
    } else {
        Fail "Python not found. Install Python 3.11 from https://www.python.org/downloads/"
    }
    if (-not (Test-Path $Py)) { Fail "Could not create the virtual environment." }
}

# 2. Python packages (re-installed only when requirements.txt changes)
Step "Installing Python packages"
$Req   = Join-Path $App "requirements.txt"
$Stamp = Join-Path $Venv ".requirements.sha256"
$hash  = (Get-FileHash $Req -Algorithm SHA256).Hash
if (-not (Test-Path $Stamp) -or (Get-Content $Stamp) -ne $hash) {
    & $Py -m pip install --upgrade pip
    & $Py -m pip install -r $Req
    if ($LASTEXITCODE -ne 0) { Fail "pip install failed (see output above)." }
    Set-Content -Path $Stamp -Value $hash -Encoding ascii
} else {
    Write-Host "    already up to date"
}

# 3. Config: .env from the template (fill in optional keys later)
Step "Checking config"
$Env = Join-Path $App ".env"
if (-not (Test-Path $Env)) {
    Copy-Item (Join-Path $App ".env.example") $Env
    Write-Host "    created Jarvis\.env from .env.example (all API keys are optional)"
} else {
    Write-Host "    Jarvis\.env found"
}

# 4. Ollama + the brain model named in .env
Step "Checking Ollama"
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Fail "Ollama not found. Install it from https://ollama.com, then run this script again."
}
$model = (Select-String -Path $Env -Pattern '^\s*OLLAMA_MODEL\s*=\s*(\S+)' |
          Select-Object -First 1).Matches.Groups[1].Value
if (-not $model) { $model = "qwen3:14b" }
$have = (& ollama list) -join "`n"
if ($have -notmatch [regex]::Escape($model)) {
    Write-Host "    pulling $model (one-time download)"
    & ollama pull $model
    if ($LASTEXITCODE -ne 0) { Fail "ollama pull $model failed." }
} else {
    Write-Host "    $model ready"
}

# 5. espeak-ng (Kokoro TTS needs it) - warn only
if (-not (Get-Command espeak-ng -ErrorAction SilentlyContinue) -and
    -not (Test-Path "C:\Program Files\eSpeak NG")) {
    Write-Host "`n[!] espeak-ng not found - text-to-speech may fail." -ForegroundColor Yellow
    Write-Host "    Install it from https://github.com/espeak-ng/espeak-ng/releases" -ForegroundColor Yellow
}

# 6. Launch
Step "Starting Jarvis - say ""Hey Jarvis"", then talk. Ctrl+C to quit."
Set-Location $App
& $Py jarvis_phase0.py
