param([switch]$SkipConnectivity)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (!(Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Python venv setup failed; install Python 3.11+." }
}
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $python -m pip install -r requirements-optional.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
& $python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Tests failed." }
. "$PSScriptRoot\scripts\windows-secrets.ps1"
Save-TraderSecrets
Import-TraderSecrets
& $python operations.py check
if (!$SkipConnectivity) {
    & $python diagnostics.py
    if ($LASTEXITCODE -ne 0) { throw "Paper account / market data connectivity check failed. Review the sanitized diagnostics above." }
}
Write-Host "Setup complete. Start with .\start-paper.ps1"
