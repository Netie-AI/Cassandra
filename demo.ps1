# One command: install deps + launch demo at http://localhost:8080
# Usage (from project root or SSD):
#   powershell -ExecutionPolicy Bypass -File .\demo.ps1
#   powershell -ExecutionPolicy Bypass -File .\demo.ps1 -InstallOnly

param(
    [switch]$InstallOnly,
    [switch]$NoBrowser
)

$demoScript = Join-Path $PSScriptRoot "scripts\demo-ready.ps1"
if (-not (Test-Path $demoScript)) {
    Write-Error "Missing $demoScript"
    exit 1
}

$argsList = @()
if ($InstallOnly) { $argsList += "-InstallOnly" }
if ($NoBrowser) { $argsList += "-NoBrowser" }

& powershell -NoProfile -ExecutionPolicy Bypass -File $demoScript @argsList
