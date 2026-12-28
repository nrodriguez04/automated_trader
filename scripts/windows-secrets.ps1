# DPAPI-protected local credential file. Readable by this Windows account only.
$script:SecretDir = Join-Path $env:LOCALAPPDATA "AutomatedTrader"
$script:SecretPath = Join-Path $script:SecretDir "credentials.json"
function Save-TraderSecrets {
    New-Item -ItemType Directory -Path $script:SecretDir -Force | Out-Null
    $values = @{}
    if (Test-Path $script:SecretPath) {
        $old = Get-Content $script:SecretPath -Raw | ConvertFrom-Json
        foreach ($property in $old.PSObject.Properties) { $values[$property.Name] = $property.Value }
    }
    foreach ($name in @("APCA_API_KEY_ID","APCA_API_SECRET_KEY","SEC_IDENTITY","DISCORD_WEBHOOK_URL")) {
        $secure = Read-Host "Enter $name (blank keeps existing value or skips)" -AsSecureString
        if ($secure.Length -gt 0) { $values[$name] = ConvertFrom-SecureString -SecureString $secure }
    }
    $values | ConvertTo-Json | Set-Content -Path $script:SecretPath -Encoding UTF8
    Write-Host "Credentials stored locally with Windows DPAPI. Do not share the file."
}
function Import-TraderSecrets {
    if (!(Test-Path $script:SecretPath)) { throw "Run setup-windows.ps1 first." }
    $values = Get-Content $script:SecretPath -Raw | ConvertFrom-Json
    foreach ($name in @("APCA_API_KEY_ID","APCA_API_SECRET_KEY","SEC_IDENTITY","DISCORD_WEBHOOK_URL")) {
        $property = $values.PSObject.Properties[$name]
        if ($property -and $property.Value) {
            $secure = ConvertTo-SecureString -String $property.Value
            $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
            try { [Environment]::SetEnvironmentVariable($name,[Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer),"Process") }
            finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
        }
    }
}
