<#
.SYNOPSIS
    One-command startup script for JARVIS AI (SmartRoom-AI)
.DESCRIPTION
    Starts the FastAPI backend + Glassmorphism Dashboard (and PWA) using the isolated .venv.
    Works on both laptop (http://localhost:8000) and smartphone on the same Wi-Fi LAN.
    Prevents duplicate backend instances and launches single-instance wake-word tray service.
#>
param(
    [ValidateSet("simulation", "hardware")]
    [string]$Mode = "",
    [int]$Port = 8000,
    [switch]$Reload,
    [switch]$WithVoice,
    [switch]$WithTray
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[ERROR] .venv not found. Run .\scripts\setup.ps1 first." -ForegroundColor Red
    exit 1
}

if ($Mode -ne "") {
    $env:SMARTROOM_MODE = $Mode
}

# Prevent duplicate server instances on the same port
$ApiBase = "http://127.0.0.1:$Port"
$AlreadyRunning = $false
try {
    $resp = Invoke-RestMethod -Uri "$ApiBase/api/health" -TimeoutSec 2
    if ($resp.status -eq "ok") { $AlreadyRunning = $true }
} catch {}

# Detect local Wi-Fi/LAN IPv4 address for smartphone access
$LanIp = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.InterfaceAlias -notmatch "Loopback|vEthernet|WSL" } |
    Select-Object -First 1 -ExpandProperty IPAddress)

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Starting JARVIS AI — SmartRoom AI" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Laptop URL     : http://localhost:$Port" -ForegroundColor Green
if ($LanIp) {
    Write-Host "  Smartphone URL : http://${LanIp}:$Port" -ForegroundColor Green
}
if ($Mode -ne "") {
    Write-Host "  Mode Override  : $Mode" -ForegroundColor Yellow
}

if ($WithVoice) {
    Write-Host "  Launching JARVIS AI Voice Client in a new terminal window..." -ForegroundColor Cyan
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$ProjectRoot'; .\.venv\Scripts\python.exe -m voice_assistant.run_voice --api-url $ApiBase"
}
if ($WithTray) {
    Write-Host "  Launching JARVIS AI Windows System Tray Service (wake-word enabled)..." -ForegroundColor Cyan
    Start-Process -FilePath $VenvPython -ArgumentList "-m", "voice_assistant.tray_app", "--api-url", $ApiBase -WorkingDirectory $ProjectRoot -WindowStyle Hidden
}

if ($AlreadyRunning) {
    Write-Host "  [INFO] JARVIS AI backend is already running at $ApiBase (duplicate skipped)." -ForegroundColor Yellow
    exit 0
}

Write-Host "  Press Ctrl+C to stop." -ForegroundColor Gray
$uvicornArgs = @("-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "$Port")
if ($Reload) {
    $uvicornArgs += "--reload"
}

& $VenvPython @uvicornArgs
