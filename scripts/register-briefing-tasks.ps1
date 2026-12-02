# Register the AI Briefing slots in Windows Task Scheduler.
# Times are LOCAL machine time. Malaysia and Singapore share UTC+8, so no conversion is needed
# on a machine set to either. Keep these in step with config/briefing.yaml (the Python side
# re-checks the slot, so a task firing on the wrong day sends nothing).
# These tasks email but do not publish the website. To publish as well, use
# register-laptop-tasks.ps1 instead (it removes these three); do not register both.
# Run from an elevated PowerShell. Pass -WeLink to also post each edition into the WeLink chats
# listed in config/welink.yaml.
param([switch]$WeLink)
$ErrorActionPreference = "Continue"
$Script = Join-Path $PSScriptRoot "run-briefing.ps1"
$Action = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$Script`"" + $(if ($WeLink) { " -WeLink" } else { "" })
$Slots = @(
    @{ Name = "Cassandra-Briefing-Morning"; Time = "07:30"; Days = "MON,TUE,WED,THU,FRI" },
    @{ Name = "Cassandra-Briefing-Evening"; Time = "20:30"; Days = "MON,TUE,WED,THU,FRI" },
    @{ Name = "Cassandra-Briefing-Weekly";  Time = "09:00"; Days = "SUN" }
)
$ok = 0
foreach ($slot in $Slots) {
    schtasks /Delete /TN $slot.Name /F *>$null
    schtasks /Create /TN $slot.Name /TR $Action /SC WEEKLY /D $slot.Days /ST $slot.Time /RU $env:USERNAME /RL HIGHEST /F /IT *>$null
    if ($LASTEXITCODE -eq 0) { Write-Host "  OK   $($slot.Name) $($slot.Days) $($slot.Time)"; $ok++ }
    else { Write-Warning "  FAIL $($slot.Name) - run PowerShell as Administrator" }
}
Write-Host "Registered $ok / $($Slots.Count) briefing tasks."
if ($ok -lt $Slots.Count) { exit 1 }
