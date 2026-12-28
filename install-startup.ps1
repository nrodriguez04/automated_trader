param([switch]$SendDiscord)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (!(Test-Path ".venv\Scripts\python.exe")) { throw "Run setup-windows.ps1 first." }
if (!(Test-Path (Join-Path $env:LOCALAPPDATA "AutomatedTrader\credentials.json"))) { throw "Set up credentials first." }
$name = "Automated Trader Paper"
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$scriptPath = Join-Path $PSScriptRoot "start-paper.ps1"
$arguments = '-NoProfile -ExecutionPolicy RemoteSigned -File "' + $scriptPath + '"'
if ($SendDiscord) { $arguments += ' -SendDiscord' }
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arguments -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Write-Host "Registered local logon task. Start manually: Start-ScheduledTask -TaskName '$name'"
Write-Host "Requires this user to be logged on and PC awake. No passwords or API keys in task arguments."
