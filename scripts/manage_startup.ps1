<#
.SYNOPSIS
    Windows Startup manager for JARVIS AI SmartRoom (user-level Startup folder, no admin required).
.EXAMPLE
    .\scripts\manage_startup.ps1 -Action status
    .\scripts\manage_startup.ps1 -Action enable
    .\scripts\manage_startup.ps1 -Action disable
#>
param(
    [ValidateSet("status", "enable", "disable")]
    [string]$Action = "status",
    [ValidateSet("hardware", "simulation")]
    [string]$Mode = "hardware"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$StartupDir = [Environment]::GetFolderPath("Startup")
$OldShortcutPath = Join-Path $StartupDir "NOVA_AI_SmartRoom.lnk"
$ShortcutPath = Join-Path $StartupDir "JARVIS_AI_SmartRoom.lnk"
$StartScript = Join-Path $ProjectRoot "scripts\start.ps1"

if ($Action -eq "status") {
    $enabled = Test-Path $ShortcutPath
    Write-Output "STARTUP_SHORTCUT=$ShortcutPath"
    Write-Output "STARTUP_ENABLED=$enabled"
    exit 0
}

if ($Action -eq "disable") {
    foreach ($p in @($ShortcutPath, $OldShortcutPath)) {
        if (Test-Path $p) {
            Remove-Item -Path $p -Force
            Write-Host "[OK] Removed startup shortcut: $p" -ForegroundColor Yellow
        }
    }
    exit 0
}

if ($Action -eq "enable") {
    if (Test-Path $OldShortcutPath) {
        Remove-Item -Path $OldShortcutPath -Force
    }
    $wsh = New-Object -ComObject WScript.Shell
    $sc = $wsh.CreateShortcut($ShortcutPath)
    $sc.TargetPath = "powershell.exe"
    $sc.Arguments = "-ExecutionPolicy Bypass -WindowStyle Minimized -File `"$StartScript`" -Mode $Mode -WithTray"
    $sc.WorkingDirectory = $ProjectRoot
    $sc.Description = "JARVIS AI — SmartRoom Backend & System Tray Voice Assistant"
    $sc.Save()
    Write-Host "[OK] Added user-level Windows Startup shortcut: $ShortcutPath" -ForegroundColor Green
}
