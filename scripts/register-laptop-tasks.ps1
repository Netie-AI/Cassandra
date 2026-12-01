# Register the daily AI Briefing on this laptop (current user, no admin needed).
# Each task runs scripts\run-daily-laptop.ps1 from THIS checkout, which fetches Gemini, builds,
# gates and publishes. Run it from the copy on the internal drive (C:\Users\<you>\Cassandra-run):
# a task that points at a removable drive fails whenever that drive is unplugged.
#
# Times are local; this laptop is on Singapore time. They sit just after each edition slot in
# config/briefing.yaml (07:30, 20:30, Sun 09:00) and inside its 90-minute window, so Gemini's own
# scheduled results have arrived first. A run outside a slot window builds and publishes nothing.
# "Cassandra Briefing Catch-up" runs at Windows sign-in and at 10:00 and 22:00: when the laptop
# was off at a slot it builds that edition late (see -CatchUp in run-daily-laptop.ps1).
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register-laptop-tasks.ps1
#   ... -Remove      delete the four tasks
param([switch]$Remove)

$Runner = Join-Path $PSScriptRoot "run-daily-laptop.ps1"
$Weekdays = @("Monday","Tuesday","Wednesday","Thursday","Friday")
$Slots = @(
    @{ Name = "Cassandra Briefing Morning"; Args = "-Update"; Triggers = @(New-ScheduledTaskTrigger -Weekly -DaysOfWeek $Weekdays -At "08:05") },
    @{ Name = "Cassandra Briefing Evening"; Args = "-Update"; Triggers = @(New-ScheduledTaskTrigger -Weekly -DaysOfWeek $Weekdays -At "20:35") },
    @{ Name = "Cassandra Briefing Weekly";  Args = "-Update"; Triggers = @(New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At "09:05") },
    @{ Name = "Cassandra Briefing Catch-up"; Args = "-CatchUp -Update"; Triggers = @(
        (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"),
        (New-ScheduledTaskTrigger -Daily -At "10:00"),
        (New-ScheduledTaskTrigger -Daily -At "22:00")) }
)
$Slots[3].Triggers[0].Delay = "PT3M"           # let Wi-Fi come up after sign-in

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
        -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Runner`" $($s.Args)" `
        -WorkingDirectory (Split-Path $PSScriptRoot -Parent)
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
    # Interactive: runs while you are signed in, so it can reach the Cassandra Chrome window.
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $s.Name -Action $action -Trigger $s.Triggers -Settings $settings `
        -Principal $principal -Description "Cassandra AI Briefing: Gemini inbox, build, gate, publish" | Out-Null
    $next = (Get-ScheduledTaskInfo -TaskName $s.Name -ErrorAction SilentlyContinue).NextRunTime
    Write-Host ("ok       {0,-28} {1,-18} next run {2}" -f $s.Name, $s.Args, $next)
}
