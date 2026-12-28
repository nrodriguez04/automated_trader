$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $python operations.py stop
Write-Host "Graceful stop requested. Wait for the supervisor to close children."
