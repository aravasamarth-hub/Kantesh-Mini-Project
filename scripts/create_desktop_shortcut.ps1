<#
.SYNOPSIS
    Creates the single Desktop Launcher shortcut: START NOVA AI.lnk
    Does NOT enable automatic Windows startup.
#>
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DesktopDir = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $DesktopDir "START NOVA AI.lnk"
$LaunchScript = Join-Path $ProjectRoot "scripts\launch_nova_ai.ps1"

$wsh = New-Object -ComObject WScript.Shell
$sc = $wsh.CreateShortcut($ShortcutPath)
$sc.TargetPath = "powershell.exe"
$sc.Arguments = "-ExecutionPolicy Bypass -File `"$LaunchScript`" -Mode hardware"
$sc.WorkingDirectory = $ProjectRoot
$sc.Description = "START NOVA AI — SmartRoom AI Personal Assistant & Dashboard"
$sc.Save()

Write-Output "DESKTOP_SHORTCUT=$ShortcutPath"
