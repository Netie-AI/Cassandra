# Cassandra daily accuracy audit — 05:45 MYT slot
Set-Location (Join-Path $PSScriptRoot "..")
$venv = Join-Path $PSScriptRoot "..\.venv\Scripts\Activate.ps1"
if (Test-Path $venv) { . $venv }
python -m src.audit.daily_audit --run
if ($LASTEXITCODE -ne 0) {
    Write-Error "[CASSANDRA] Audit exited $LASTEXITCODE"
    exit $LASTEXITCODE
}
