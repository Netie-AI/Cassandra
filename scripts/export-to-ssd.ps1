param(
    [string]$Dest = "D:\Cassandra",
    [string]$Src = ""
)

if (-not $Src) {
    $Src = Split-Path $PSScriptRoot -Parent
}

if (-not (Test-Path $Src)) {
    Write-Error "Source not found: $Src"
    exit 1
}

$parent = Split-Path $Dest -Parent
if ($parent -and -not (Test-Path $parent)) {
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
}
New-Item -ItemType Directory -Path $Dest -Force | Out-Null

Write-Host "Copying $Src -> $Dest ..."
robocopy $Src $Dest /E /XD .venv __pycache__ node_modules .pytest_cache /XF "*.pyc" "hi.pdf"
$rc = $LASTEXITCODE
if ($rc -ge 8) {
    Write-Error "robocopy failed with exit code $rc"
    exit $rc
}

if (Test-Path "$Src\.env") {
    Copy-Item "$Src\.env" "$Dest\.env" -Force
    Write-Host "Copied .env"
} else {
    Write-Warning ".env not found in source; demo will use .env.example on first run"
}

@("Cpanel.md", "hi.pdf") | ForEach-Object {
    $stale = Join-Path $Dest $_
    if (Test-Path $stale) { Remove-Item $stale -Force }
}

if (Test-Path "$Src\reports") {
    robocopy "$Src\reports" "$Dest\reports" /E | Out-Null
}
if (Test-Path "$Src\knowledge") {
    robocopy "$Src\knowledge" "$Dest\knowledge" /E | Out-Null
}
if (Test-Path "$Src\store") {
    robocopy "$Src\store" "$Dest\store" /E /XF "*.sqlite-wal" "*.sqlite-shm" | Out-Null
}

@"
CASSANDRA DEMO — ONE COMMAND
============================

From this folder (SSD or laptop):

  powershell -ExecutionPolicy Bypass -File .\demo.ps1

That will:
  1. Create .venv (if needed)
  2. pip install -r requirements.txt
  3. Start API on http://localhost:8080
  4. Open the dashboard in your browser

Install only (no server):

  powershell -ExecutionPolicy Bypass -File .\demo.ps1 -InstallOnly

Manual start after install:

  .\scripts\start.ps1

Demo pages:
  http://localhost:8080/
  http://localhost:8080/newspaper-report.html
  http://localhost:8080/stocks/MU/
  http://localhost:8080/pricing.html
  http://localhost:8080/ops  (localhost only)

Requirements: Python 3.11+ on PATH, internet for pip on first run.
.env is included in this copy for live API keys.
"@ | Set-Content "$Dest\DEMO.md" -Encoding UTF8

@"
RESTORE ON NEW LAPTOP
=====================
1. Plug in SSD or copy this folder to the new machine
2. cd D:\Cassandra   (or your copy path)
3. powershell -ExecutionPolicy Bypass -File .\demo.ps1
4. Import scripts\register-task-*.xml into Task Scheduler (optional, for daily runs)
"@ | Set-Content "$Dest\RESTORE.md" -Encoding UTF8

Write-Host ""
Write-Host "Done. SSD demo bundle: $Dest" -ForegroundColor Green
Write-Host "One command:  powershell -ExecutionPolicy Bypass -File $Dest\demo.ps1" -ForegroundColor Green
Write-Host "(robocopy exit $rc)"
