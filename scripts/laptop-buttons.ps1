# Desktop and Start-menu buttons for Cassandra on this laptop (current user, no admin needed).
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\laptop-buttons.ps1          create
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\laptop-buttons.ps1 -Remove  delete
#
# Buttons:
#   Cassandra Briefing          open today's briefing (SITE_URL from .env)
#   Cassandra - Run briefing    build and publish now if today's edition is missing (window stays
#                               open with the log; nothing is emailed)
#   Cassandra - Briefing log    open reports\briefings\laptop-run.log
#   Cassandra - Start app       start the local Cassandra app on port 8080 and open it; it stops by
#                               itself after 60 minutes with no requests
#   Cassandra - Stop app        stop the local app now
param([switch]$Remove)

$Root = Split-Path $PSScriptRoot -Parent
$Ps = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$Dirs = @([Environment]::GetFolderPath("Desktop"), (Join-Path ([Environment]::GetFolderPath("Programs")) "Cassandra"))
New-Item -ItemType Directory -Force $Dirs[1] | Out-Null
$Shell = New-Object -ComObject WScript.Shell
function Get-DotEnvValue([string]$Name) {
    $f = Join-Path $Root ".env"
    if (-not (Test-Path $f)) { return "" }
    $line = Get-Content $f | Where-Object { $_ -match "^\s*$Name\s*=" } | Select-Object -Last 1
    if ($line) { return ($line -split "=", 2)[1].Trim().Trim('"') } else { return "" }
}
$SiteUrl = if ($env:SITE_URL) { $env:SITE_URL } elseif (Get-DotEnvValue "SITE_URL") { Get-DotEnvValue "SITE_URL" } else { "" }

$Buttons = @(
    @{ Name = "Cassandra - Run briefing"; Target = $Ps; Icon = "$env:SystemRoot\System32\shell32.dll,238"
       Args = "-NoProfile -ExecutionPolicy Bypass -Command `"& '$Root\scripts\run-daily-laptop.ps1' -CatchUp -Update; Read-Host 'Done. Press Enter to close'`"" },
    @{ Name = "Cassandra - Briefing log"; Target = "$env:SystemRoot\notepad.exe"; Icon = "$env:SystemRoot\System32\shell32.dll,70"
       Args = "`"$Root\reports\briefings\laptop-run.log`"" },
    @{ Name = "Cassandra - Start app"; Target = $Ps; Icon = "$env:SystemRoot\System32\shell32.dll,137"
       Args = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\scripts\app-local.ps1`" -Start" },
    @{ Name = "Cassandra - Stop app"; Target = $Ps; Icon = "$env:SystemRoot\System32\shell32.dll,131"
       Args = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\scripts\app-local.ps1`" -Stop" }
)

foreach ($dir in $Dirs) {
    foreach ($b in $Buttons) {
        $path = Join-Path $dir "$($b.Name).lnk"
        Remove-Item $path -ErrorAction SilentlyContinue
        if ($Remove) { continue }
        $lnk = $Shell.CreateShortcut($path)
        $lnk.TargetPath = $b.Target
        $lnk.Arguments = $b.Args
        $lnk.WorkingDirectory = $Root
        $lnk.IconLocation = $b.Icon
        $lnk.Save()
    }
    $url = Join-Path $dir "Cassandra Briefing.url"
    Remove-Item $url -ErrorAction SilentlyContinue
    if (-not $Remove) {
        if (-not $SiteUrl) { throw "Set SITE_URL in $Root\.env before creating the briefing shortcut (see .env.example)." }
        Set-Content -Path $url -Encoding ascii -Value "[InternetShortcut]`r`nURL=$SiteUrl`r`nIconFile=$env:SystemRoot\System32\shell32.dll`r`nIconIndex=13`r`n"
    }
}
if ($Remove) { Remove-Item $Dirs[1] -Recurse -ErrorAction SilentlyContinue; Write-Host "buttons removed" }
else { Write-Host ("buttons: {0} in {1} and {2}" -f ($Buttons.Count + 1), $Dirs[0], $Dirs[1]) }
