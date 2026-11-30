# Install everything and open the Cassandra demo in your browser.
# Called by demo.ps1 at project root.

param(
    [switch]$InstallOnly,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

function Write-Step([string]$msg) {
    Write-Host "[Cassandra] $msg" -ForegroundColor Cyan
}

Write-Step "Project root: $Root"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python not found. Install Python 3.11+ and add it to PATH."
    exit 1
}

foreach ($dir in @("store", "store\cache", "store\evidence", "store\ohlcv", "knowledge", "reports")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $Root $dir) | Out-Null
}

$venvPy = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPy)) {
    Write-Step "Creating virtual environment..."
    python -m venv .venv
}

Write-Step "Installing dependencies (first run may take 1-2 min)..."
& $venvPy -m pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Error "pip install failed. Check Python and network."
    exit 1
}

if (-not (Test-Path (Join-Path $Root ".env"))) {
    if (Test-Path (Join-Path $Root ".env.example")) {
        Copy-Item (Join-Path $Root ".env.example") (Join-Path $Root ".env")
        Write-Warning ".env missing — copied .env.example. Add API keys for live data."
    } else {
        Write-Warning ".env missing — demo UI works; live scores need keys in .env"
    }
}

Write-Step "Install complete."

if ($InstallOnly) {
    Write-Host ""
    Write-Host "  Start demo:  .\demo.ps1" -ForegroundColor Green
    Write-Host "  Or:          .\scripts\start.ps1" -ForegroundColor Green
    Write-Host "  Dashboard:   http://localhost:8080" -ForegroundColor Green
    exit 0
}

$port = 8080
$uri = "http://localhost:$port"

Write-Step "Starting API on $uri ..."
$startScript = Join-Path $Root "scripts\start.ps1"
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-ExecutionPolicy", "Bypass",
    "-File", $startScript
) -WorkingDirectory $Root

if (-not $NoBrowser) {
    Write-Step "Waiting for server..."
    $ready = $false
    foreach ($i in 1..30) {
        Start-Sleep -Seconds 1
        try {
            $r = Invoke-WebRequest -Uri "$uri/api/health" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
            if ($r.StatusCode -eq 200) { $ready = $true; break }
        } catch {
            try {
                $r = Invoke-WebRequest -Uri $uri -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
                if ($r.StatusCode -eq 200) { $ready = $true; break }
            } catch { }
        }
    }
    if ($ready) {
        Start-Process $uri
        Write-Host ""
        Write-Host "  Demo ready: $uri" -ForegroundColor Green
        Write-Host "  Pages:      /  /newspaper-report.html  /stocks/MU  /pricing" -ForegroundColor Green
        Write-Host "  Close the API window to stop the server." -ForegroundColor Yellow
    } else {
        Write-Warning "Server slow to start. Open $uri manually when the API window shows ready."
    }
}
