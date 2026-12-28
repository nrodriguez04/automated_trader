param([switch]$SendDiscord)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (!(Test-Path $python)) { throw "Run setup-windows.ps1 first." }
. "$PSScriptRoot\scripts\windows-secrets.ps1"
Import-TraderSecrets
& $python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
if ($SendDiscord) { & $python operations.py start --send-discord }
else { & $python operations.py start }
exit $LASTEXITCODE
