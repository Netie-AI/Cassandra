#Requires -Version 7
<#
.SYNOPSIS
  Copy one key from the local OpenVault (the laptop's central key store on C:) into an .env file.

.DESCRIPTION
  The founder adds keys with C:\Users\oojia\.dms\Add-Keys.ps1, which puts them in OpenVault.
  Cassandra's scheduled runs read C:\Users\oojia\Cassandra-run\.env and must not depend on
  OpenVault being up at 08:05 or 20:35 (the Netie stack stops itself when idle), so the key is
  copied once into that .env. Run it again after the key changes in the vault.

  Prints only the key name, the vault row it came from and the key's length. Never the value.
  OpenVault writes one audit line per reveal.

.EXAMPLE
  pwsh -File scripts\vault-key-to-env.ps1
  pwsh -File scripts\vault-key-to-env.ps1 -Name ANTHROPIC_API_KEY -EnvFile C:\Users\oojia\Cassandra-run\.env
#>
param(
    [string]$Name = "ANTHROPIC_API_KEY",
    [string]$EnvFile = "C:\Users\oojia\Cassandra-run\.env",
    [string]$OV = "http://127.0.0.1:5000",
    [switch]$IfMissing        # do nothing when the .env already has a value for $Name
)
$ErrorActionPreference = "Stop"

$pattern = "^\s*$([regex]::Escape($Name))\s*="
$lines = if (Test-Path $EnvFile) { @(Get-Content -LiteralPath $EnvFile) } else { @() }
if ($IfMissing -and ($lines | Where-Object { $_ -match "$pattern\s*\S" })) {
    Write-Host "$Name already set in $EnvFile"
    return
}

$OvHome = if ($env:OPENVAULT_HOME) { $env:OPENVAULT_HOME }
          elseif (Test-Path "C:\netie-run\openvault-home\admin_token") { "C:\netie-run\openvault-home" }
          else { "E:\OpenVault\.openvault" }
$AdminPath = Join-Path $OvHome "admin_token"
if (-not (Test-Path $AdminPath)) { throw "OpenVault admin token not found at $AdminPath" }

$st = try { Invoke-RestMethod -Uri "$OV/api/freeroute/status" -TimeoutSec 5 } catch { $null }
if ($null -eq $st) { throw "OpenVault is not running on $OV. Start it: pwsh -File C:\netie-run\Start-NetieRun.ps1 -Only openvault" }
if ($st.sealed) { throw "The vault is locked. Unlock it first (C:\Users\oojia\.dms\Enable-AutoUnlock.ps1)." }

$admin = (Get-Content -Raw $AdminPath).Trim()
$secret = $null
try {
    $list = Invoke-RestMethod -Uri "$OV/api/keys" -Headers @{ "X-OpenVault-Admin" = $admin } -TimeoutSec 15
    # The plain label first (what Add-Keys.ps1 writes), then an imported "NAME (.env)" copy.
    $rows = @($list.keys) | Where-Object { $_.enabled -and $_.lifecycle -eq "active" -and
                                          ($_.label -eq $Name -or $_.label -like "$Name (*") }
    $row = @($rows | Sort-Object { $_.label -ne $Name }) | Select-Object -First 1
    if (-not $row) { throw "No active $Name in the vault. Add it with C:\Users\oojia\.dms\Add-Keys.ps1." }

    $r = Invoke-RestMethod -Uri "$OV/api/keys/$($row.id)/secret" -TimeoutSec 15 `
        -Headers @{ "X-OpenVault-Admin" = $admin; "X-OpenVault-Reveal" = "intentional" }
    $secret = ([string]$r.secret).Trim()
    $r = $null
    if (-not $secret) { throw "The vault returned an empty value for $Name." }

    $out = [System.Collections.Generic.List[string]]::new()
    $done = $false
    foreach ($l in $lines) {
        if ($l -match $pattern) {
            if (-not $done) { $out.Add("$Name=$secret"); $done = $true }
            continue                     # drop duplicate lines for the same name
        }
        $out.Add($l)
    }
    if (-not $done) { $out.Add("$Name=$secret") }
    $dir = Split-Path -Parent $EnvFile
    if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
    [IO.File]::WriteAllLines($EnvFile, $out, [Text.UTF8Encoding]::new($false))
    Write-Host ("{0} copied from vault row '{1}' into {2} ({3} characters)." -f $Name, $row.label, $EnvFile, $secret.Length) -ForegroundColor Green
} finally {
    $secret = $null; $admin = $null; $out = $null
}
