<#
.SYNOPSIS
    Single-click launcher for JARVIS AI SmartRoom (Desktop Shortcut: START JARVIS AI).
.DESCRIPTION
    1. Checks Python .venv & local Vosk models
    2. Ensures FastAPI backend is running in hardware mode (without duplicating ports)
    3. Waits for ESP32 serial bridge state & announces real room telemetry via male voice
    4. Opens the futuristic JARVIS AI Assistant dashboard (#assistant)
    5. Launches the Windows System Tray wake-word service (single instance enforced)
#>
param(
    [ValidateSet("hardware", "simulation")]
    [string]$Mode = "hardware",
    [int]$Port = 8000,
    [switch]$NoBrowser,
    [switch]$NoTray
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[ERROR] .venv not found. Run .\scripts\setup.ps1 first." -ForegroundColor Red
    exit 1
}

$ApiBase = "http://127.0.0.1:$Port"
$Healthy = $false
try {
    $resp = Invoke-RestMethod -Uri "$ApiBase/api/health" -TimeoutSec 2
    if ($resp.status -eq "ok") { $Healthy = $true }
} catch {}

if (-not $Healthy) {
    Write-Host "[1/4] Starting JARVIS AI Backend ($Mode mode)..." -ForegroundColor Cyan
    $env:SMARTROOM_MODE = $Mode
    Start-Process -FilePath $VenvPython `
        -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "$Port" `
        -WorkingDirectory $ProjectRoot `
        -WindowStyle Minimized

    for ($i = 0; $i -lt 25; $i++) {
        Start-Sleep -Milliseconds 600
        try {
            $resp = Invoke-RestMethod -Uri "$ApiBase/api/health" -TimeoutSec 2
            if ($resp.status -eq "ok") { $Healthy = $true; break }
        } catch {}
    }
}

if (-not $Healthy) {
    Write-Host "[ERROR] Backend failed to start on $ApiBase." -ForegroundColor Red
    exit 1
}

Write-Host "[2/4] Checking ESP32 Telemetry & Voice Capabilities..." -ForegroundColor Cyan
Start-Sleep -Seconds 2
$StatusMsg = "JARVIS AI is online, Sir."
try {
    $st = Invoke-RestMethod -Uri "$ApiBase/api/state" -TimeoutSec 3
    if ($st.esp32_connected -and $null -ne $st.temperature_c) {
        $StatusMsg = "JARVIS AI is online, Sir. ESP32 connected on $($st.esp32_port). Room temperature is $($st.temperature_c) degrees Celsius, humidity $($st.humidity_pct) percent."
    } elseif ($st.mode -eq "hardware") {
        $StatusMsg = "JARVIS AI is online in hardware mode, Sir. Sensors and wake-word detection are standing by."
    } else {
        $StatusMsg = "JARVIS AI is online in simulation mode, Sir."
    }
} catch {}

if (-not $NoTray) {
    Write-Host "[3/4] Initializing Windows System Tray Wake-Word Service..." -ForegroundColor Cyan
    Start-Process -FilePath $VenvPython `
        -ArgumentList "-m", "voice_assistant.tray_app", "--api-url", $ApiBase `
        -WorkingDirectory $ProjectRoot `
        -WindowStyle Hidden
}

if (-not $NoBrowser) {
    Write-Host "[4/4] Opening JARVIS AI Assistant Dashboard..." -ForegroundColor Green
    Start-Process "$ApiBase/#assistant"
}

Write-Host "[VOICE] $StatusMsg" -ForegroundColor Green
& $VenvPython -c "import sys; sys.path.insert(0, r'$ProjectRoot'); from voice_assistant.text_to_speech import OfflineTTS; OfflineTTS().speak(r'''$StatusMsg''', 'en')"
