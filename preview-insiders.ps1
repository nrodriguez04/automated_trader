$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
. "$PSScriptRoot\scripts\windows-secrets.ps1"
Import-TraderSecrets
New-Item -ItemType Directory -Path "data" -Force | Out-Null
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $python insider.py --state data/insider.db --output data/insider.json
exit $LASTEXITCODE
