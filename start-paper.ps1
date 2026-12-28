param([switch]$SendDiscord)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
python operations.py check
if ($LASTEXITCODE -ne 0) { throw "Preflight failed" }
if ($SendDiscord) { python operations.py start --send-discord }
else { python operations.py start }
