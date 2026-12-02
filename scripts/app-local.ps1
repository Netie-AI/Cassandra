# Start or stop the local Cassandra app (FastAPI on 127.0.0.1:8080), with an idle stop.
#
#   app-local.ps1 -Start [-IdleMinutes 60]   start it (or just open it if it is already up); this
#                                            script then watches the request log and stops the app
#                                            after IdleMinutes with no request
#   app-local.ps1 -Stop                      stop it now
param([switch]$Start, [switch]$Stop, [switch]$NoOpen, [int]$IdleMinutes = 60, [int]$Port = 8080)

$Root = Split-Path $PSScriptRoot -Parent
$Url = "http://127.0.0.1:$Port/"
$Log = Join-Path $Root "reports\api-local.log"

function Test-Up {
    $c = New-Object System.Net.Sockets.TcpClient
    try { $c.Connect("127.0.0.1", $Port); return $true } catch { return $false } finally { $c.Dispose() }
}

function Get-AppProcess {
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -match "uvicorn\s+api\.main:app" -and $_.CommandLine -match "--port\s+$Port" }
}

if ($Stop) {
    Get-AppProcess | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    exit 0
}
if (-not $Start) { Write-Host "use -Start or -Stop"; exit 2 }

if (Test-Up) { if (-not $NoOpen) { Start-Process $Url }; exit 0 }
New-Item -ItemType Directory -Force (Split-Path $Log) | Out-Null
$py = Join-Path $Root ".venv\Scripts\python.exe"
$p = Start-Process -FilePath $py -WorkingDirectory $Root -NoNewWindow -PassThru `
    -ArgumentList "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "$Port" `
    -RedirectStandardOutput $Log -RedirectStandardError "$Log.err"
for ($i = 0; $i -lt 30 -and -not (Test-Up); $i++) { Start-Sleep -Milliseconds 500 }
if (-not $NoOpen) { Start-Process $Url }

# Idle stop: uvicorn writes one access-log line per request, so the log files' last write time is
# the last request.
while (-not $p.HasExited) {
    Start-Sleep -Seconds 60
    $last = (Get-Item $Log, "$Log.err" -ErrorAction SilentlyContinue | Measure-Object LastWriteTime -Maximum).Maximum
    if ($last -and ((Get-Date) - $last).TotalMinutes -ge $IdleMinutes) {
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        break
    }
}
