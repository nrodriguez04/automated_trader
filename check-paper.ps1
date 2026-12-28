$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
. "$PSScriptRoot\scripts\windows-secrets.ps1"
Import-TraderSecrets
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $python diagnostics.py
exit $LASTEXITCODE
