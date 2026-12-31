param(
    [switch]$Enable,
    [switch]$Disable,
    [switch]$Status
)

$taskName = "JARVIS_AI_SmartRoom"
$projectDir = Split-Path -Parent $PSScriptRoot
$batPath = Join-Path $projectDir "START_JARVIS.bat"

if ($Disable) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "STARTUP_DISABLED=$taskName"
    exit 0
}

if ($Enable) {
    $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$batPath`"" -WorkingDirectory $projectDir
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 0)
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Description "JARVIS AI SmartRoom Background Launcher" -Force | Out-Null
    Write-Host "STARTUP_ENABLED=$taskName"
    exit 0
}

$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "STARTUP_STATUS=ENABLED State=$($existing.State)"
} else {
    Write-Host "STARTUP_STATUS=DISABLED"
}
