# Register the daily AI Briefing on this laptop (current user, no admin needed).
# Each task runs scripts\run-daily-laptop.ps1, which fetches Gemini, builds, gates and publishes.
# Times are local; this laptop is on Singapore time. They sit just after each edition slot in
# config/briefing.yaml (07:30, 20:30, Sun 09:00) and inside its 90-minute window, so Gemini's own
# scheduled results have arrived first. A run outside a slot window builds and publishes nothing.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register-laptop-tasks.ps1
#   ... -Remove      delete the three tasks
param([switch]$Remove)

$Runner = Join-Path $PSScriptRoot "run-daily-laptop.ps1"
$Slots = @(
    @{ Name = "Cassandra Briefing Morning"; At = "08:05"; Days = @("Monday","Tuesday","Wednesday","Thursday","Friday") },
    @{ Name = "Cassandra Briefing Evening"; At = "20:35"; Days = @("Monday","Tuesday","Wednesday","Thursday","Friday") },
    @{ Name = "Cassandra Briefing Weekly";  At = "09:05"; Days = @("Sunday") }
)

# The older register-briefing-tasks.ps1 names: remove them so an edition is not built twice.
foreach ($old in "Cassandra-Briefing-Morning", "Cassandra-Briefing-Evening", "Cassandra-Briefing-Weekly") {
    if (Get-ScheduledTask -TaskName $old -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $old -Confirm:$false -ErrorAction SilentlyContinue
        if (Get-ScheduledTask -TaskName $old -ErrorAction SilentlyContinue) {
            Write-Warning "$old is still registered; delete it from an elevated PowerShell"
        }
    }
}

foreach ($s in $Slots) {
    Unregister-ScheduledTask -TaskName $s.Name -Confirm:$false -ErrorAction SilentlyContinue
    if ($Remove) { Write-Host "removed  $($s.Name)"; continue }
    $action = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Runner`"" `
        -WorkingDirectory (Split-Path $PSScriptRoot -Parent)
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $s.Days -At $s.At
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
    # Interactive: runs while you are signed in, so it can reach the Cassandra Chrome window.
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $s.Name -Action $action -Trigger $trigger -Settings $settings `
        -Principal $principal -Description "Cassandra AI Briefing: Gemini inbox, build, gate, publish" | Out-Null
    $next = (Get-ScheduledTaskInfo -TaskName $s.Name).NextRunTime
    Write-Host ("ok       {0,-28} {1} {2}  next run {3}" -f $s.Name, ($s.Days -join ","), $s.At, $next)
}
