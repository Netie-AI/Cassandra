# Daily AI Briefing on this Windows laptop: Gemini inbox -> build -> gate -> publish to GitHub Pages.
# The Windows twin of scripts/run_daily_box.sh. Task Scheduler calls it (register-laptop-tasks.ps1).
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-daily-laptop.ps1
#   ... -PublishOnly        publish what is already in reports\briefings (no fetch, no build)
#   ... -Email              also email confirmed subscribers (off by default)
#   ... -RequireGemini      stop, like the box, when the Gemini fetch fails (default: publish the
#                           API-key edition without the Gemini inbox and log a warning)
#   ... -CatchUp            at Windows sign-in: if the laptop was off at the slot, build today's
#                           missed morning (09:00-13:00), evening (after 21:00) or Sunday weekly late
#   ... -Update             first fast-forward this checkout to the latest pushed code (the run copy
#                           on C: uses it, so the schedule never depends on the removable E: drive)
#
# Gemini: scripts/gemini_fetch.py attaches to Cassandra's own Chrome (profile
# %LOCALAPPDATA%\cassandra-chrome, debugging on 127.0.0.1:9223, signed in once by hand). This
# script starts that Chrome if it is not running and closes it again afterwards (the sign-in is
# kept in the profile). It never types a password and never prints a key. When the browser fetch
# fails (signed out, no results) on a weekday, scripts\gemini_scout.py runs the same scout over the
# API key with Google Search instead; that needs search enabled (billing) on the key's Google project.
#
# BRIEFING_SITE_DIR: a gh-pages checkout (default ..\Cassandra-site, cloned when missing).
# SITE_URL: the public address readers open (environment, then .env; see SITE_URL in .env.example).
param([switch]$PublishOnly, [switch]$Email, [switch]$RequireGemini, [switch]$CatchUp, [switch]$Update,
      [string]$Edition = "auto")

# Continue, not Stop: Windows PowerShell 5 turns any stderr line from python or git into a
# terminating error under Stop. Every step below checks its exit code instead.
$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8    # python prints UTF-8 (the Chinese message)
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$Site = if ($env:BRIEFING_SITE_DIR) { $env:BRIEFING_SITE_DIR } else { Join-Path (Split-Path $Root -Parent) "Cassandra-site" }
function Get-DotEnvValue([string]$Name) {
    # One non-secret setting from .env (Task Scheduler does not load .env into the environment).
    $f = Join-Path $Root ".env"
    if (-not (Test-Path $f)) { return "" }
    $line = Get-Content $f | Where-Object { $_ -match "^\s*$Name\s*=" } | Select-Object -Last 1
    if ($line) { return ($line -split "=", 2)[1].Trim().Trim('"') } else { return "" }
}
function Resolve-SiteUrl {
    if ($env:SITE_URL) { return $env:SITE_URL }
    $fromEnv = Get-DotEnvValue "SITE_URL"
    if ($fromEnv) { return $fromEnv }
    $pub = if ($env:PUBLIC_SITE_URL) { $env:PUBLIC_SITE_URL } else { Get-DotEnvValue "PUBLIC_SITE_URL" }
    if ($pub -and $pub -notmatch '<YOUR_') { return ($pub.TrimEnd('/') + "/briefing/") }
    throw "SITE_URL is not set. Add SITE_URL=... to .env (see .env.example)."
}
$SiteUrl = Resolve-SiteUrl
$Log = Join-Path $Root "reports\briefings\laptop-run.log"
$env:PYTHONIOENCODING = "utf-8"
New-Item -ItemType Directory -Force (Split-Path $Log) | Out-Null

function Write-Log([string]$msg) {
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Write-Host $line
    Add-Content -Path $Log -Value $line -Encoding utf8
}

function Invoke-Py([string[]]$PyArgs) {
    # Runs python, sends its output to the log, returns the exit code.
    $out = & $Py @PyArgs 2>&1
    $code = $LASTEXITCODE
    foreach ($l in $out) {
        $text = if ($l -is [System.Management.Automation.ErrorRecord]) { $l.Exception.Message } else { "$l" }
        Write-Log ("  " + $text.TrimEnd())
    }
    return $code
}

function Start-GeminiChrome {
    # Returns $true when this run started Chrome, so the run closes it again after the fetch.
    $up = $false
    try { Invoke-RestMethod "http://127.0.0.1:9223/json/version" -TimeoutSec 3 | Out-Null; $up = $true } catch {}
    if ($up) { return $false }
    $chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
                "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
                "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $chrome) { Write-Log "WARN Chrome not found; Gemini inbox skipped"; return $false }
    $profileDir = Join-Path $env:LOCALAPPDATA "cassandra-chrome"
    Start-Process -FilePath $chrome -WindowStyle Minimized -ArgumentList @(
        "--remote-debugging-port=9223", "--remote-debugging-address=127.0.0.1",
        "--user-data-dir=`"$profileDir`"", "--no-first-run", "https://gemini.google.com/app")
    Start-Sleep -Seconds 12      # let the Gemini tab render before the fetch attaches
    return $true
}

if ($CatchUp) {
    # The laptop was off or asleep at the slot. Build what today is missing, late, once.
    $sgNow = [System.TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTime]::UtcNow, "Singapore Standard Time")
    $day = $sgNow.ToString("yyyy-MM-dd")
    $have = { param($e) Test-Path (Join-Path $Root "reports\briefings\$day-$e.json") }
    $weekday = $sgNow.DayOfWeek -notin @("Saturday", "Sunday")
    $Edition = ""
    if ($weekday -and $sgNow.Hour -ge 21 -and -not (& $have "evening")) { $Edition = "evening" }
    elseif ($weekday -and $sgNow.Hour -ge 9 -and $sgNow.Hour -lt 13 -and -not (& $have "morning")) { $Edition = "morning" }
    elseif ($sgNow.DayOfWeek -eq "Sunday" -and $sgNow.Hour -ge 10 -and $sgNow.Hour -lt 18 -and -not (& $have "weekly")) { $Edition = "weekly" }
    if (-not $Edition) { exit 0 }                  # nothing missed, or too late to be useful
    Write-Log "catch-up: today's $Edition edition was missed (laptop off at the slot); building it late"
}

Write-Log "=== run start (edition=$Edition publishOnly=$PublishOnly email=$Email update=$Update)"

if ($Update) {
    git -C $Root pull --quiet --ff-only 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { Write-Log "WARN code update failed; running the code already here" }
    else { Write-Log ("code: " + (git -C $Root log --oneline -1)) }
}

if (-not $PublishOnly) {
    # 1. Gemini inbox (scheduled results / named chat), read from the signed-in Chrome
    $started = Start-GeminiChrome
    $rc = Invoke-Py @("scripts\gemini_fetch.py")
    if ($started) { Invoke-Py @("scripts\gemini_fetch.py", "--close-browser") | Out-Null }
    if ($rc -eq 0) {
        $env:CASSANDRA_GEMINI_INBOX = "1"
        Write-Log "gemini inbox: ok"
    } else {
        $why = switch ($rc) { 3 { "needs-login (sign in again in the Cassandra Chrome window)" } 4 { "none-found (chat or scheduled results missing)" } 5 { "unparsed (no table rows)" } default { "exit $rc" } }
        if ($RequireGemini) { Write-Log "FAIL gemini fetch: $why"; exit $rc }
        Write-Log "WARN gemini fetch: $why"
        # Fallback with no browser: the same scout prompt over the API key with Google Search
        # (scripts\gemini_scout.py). Exit 3 = search not enabled on the key (free tier), 4 = no row checked out.
        $sgDay = ([System.TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTime]::UtcNow, "Singapore Standard Time")).DayOfWeek
        $scoutEdition = if ($Edition -in @("morning", "evening")) { $Edition } else { "auto" }
        if ($Edition -ne "weekly" -and $sgDay -notin @("Saturday", "Sunday")) {
            $src = Invoke-Py @("scripts\gemini_scout.py", "--edition", $scoutEdition)
            if ($src -eq 0) { $env:CASSANDRA_GEMINI_INBOX = "1"; Write-Log "gemini inbox: API scout ok" }
            else { $env:CASSANDRA_GEMINI_INBOX = "0"; Write-Log "WARN API scout exit $src; building from feeds (Google News searches) and API editors only" }
        } else {
            $env:CASSANDRA_GEMINI_INBOX = "0"
        }
    }

    # 2. Build the due edition (exits quietly when nothing is due)
    $buildArgs = @("-m", "src.briefing", "--edition", $Edition)
    if ($Email) { $buildArgs += "--send" }
    $rc = Invoke-Py $buildArgs
    if ($rc -ne 0) { Write-Log "FAIL build exited $rc"; exit $rc }

    # 3. Gate: only this run's edition, never a held one, never raw wire copy
    $decision = & $Py -m src.briefing.gate 2>&1
    $rc = $LASTEXITCODE
    Write-Log "gate: $decision"
    if ($rc -ne 0) { Write-Log "FAIL gate blocked publish"; exit $rc }
    if ("$decision" -match "nothing due") { Write-Log "nothing due, not publishing"; exit 0 }
}

# 4. Publish to the gh-pages checkout
if (-not (Test-Path (Join-Path $Site ".git"))) {
    Write-Log "cloning gh-pages into $Site"
    git clone --quiet --branch gh-pages --single-branch https://github.com/Netie-AI/Cassandra.git $Site
}
$branch = git -C $Site rev-parse --abbrev-ref HEAD
if ($branch -ne "gh-pages") { Write-Log "FAIL site checkout is on $branch, expected gh-pages"; exit 1 }
git -C $Site pull --quiet --ff-only
$data = Join-Path $Site "briefing\data"
New-Item -ItemType Directory -Force $data | Out-Null
Get-ChildItem (Join-Path $Root "reports\briefings") -Filter "????-??-??-*.json" | Copy-Item -Destination $data -Force

$sg = [System.TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTime]::UtcNow, "Singapore Standard Time")
if ($sg.DayOfWeek -eq "Friday" -and $sg.Hour -ge 18) {
    $rc = Invoke-Py @("-m", "src.briefing.comic", $data, (Join-Path $Site "briefing"))
    if ($rc -ne 0) { Write-Log "WARN weekly comic failed, edition continues" }
}
$rc = Invoke-Py @("scripts\briefing_site.py", (Join-Path $Site "briefing"), $data, $SiteUrl)
if ($rc -ne 0) { Write-Log "FAIL site build exited $rc"; exit $rc }

# 5. Second home on the cPanel host (Spaceship), when SITE_FTP_* are set in .env. Exit 2 = not set.
$rc = Invoke-Py @("scripts\publish_ftp.py", (Join-Path $Site "briefing"))
$ftpFailed = ($rc -eq 1)
if ($ftpFailed) { Write-Log "FAIL ftp upload; GitHub Pages copy still goes out" }

git -C $Site config user.name "cassandra-briefing"
git -C $Site config user.email "cassandra-briefing@users.noreply.github.com"
git -C $Site add briefing
git -C $Site diff --cached --quiet
if ($LASTEXITCODE -eq 0) { Write-Log "nothing new for gh-pages"; if ($ftpFailed) { exit 1 } else { exit 0 } }
git -C $Site commit --quiet -m ("briefing: " + (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mmZ"))
git -C $Site push --quiet
if ($LASTEXITCODE -ne 0) { Write-Log "FAIL push to gh-pages"; exit 1 }
Write-Log "published $SiteUrl"
if ($ftpFailed) { exit 1 }
