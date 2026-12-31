<#
.SYNOPSIS
    NOVA AI (SmartRoom-AI) Idempotent Setup Script
.DESCRIPTION
    Safely prepares the local development environment without reinstalling
    already-working tools or performing unapproved administrator changes.
    - Creates isolated Python .venv
    - Installs Python requirements
    - Installs local Arduino CLI in .tools\arduino-cli if missing (non-admin)
    - Optionally installs ESP32 board core when -InstallEsp32Core is passed
    - Creates .env from .env.example if missing
#>
param(
    [switch]$InstallArduinoCli,
    [switch]$InstallEsp32Core,
    [switch]$SkipPipInstall
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== NOVA AI (SmartRoom-AI) Safe Setup ===" -ForegroundColor Cyan

# 1. Ensure .env exists (without overwriting existing config)
$EnvFile = Join-Path $ProjectRoot ".env"
$EnvExample = Join-Path $ProjectRoot ".env.example"
if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "[OK] Created .env from .env.example (default mode: simulation)" -ForegroundColor Green
} else {
    Write-Host "[SKIP] .env already exists." -ForegroundColor Gray
}

# 2. Check Python
$PythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCmd) {
    throw "Python 3.10+ is required but was not found in PATH."
}
$PyVer = & python --version 2>&1
Write-Host "[OK] Using $PyVer" -ForegroundColor Green

# 3. Create isolated Python virtual environment (.venv)
$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[INFO] Creating isolated Python virtual environment at .venv ..." -ForegroundColor Yellow
    $UvCmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($UvCmd) {
        & uv venv $VenvDir --python 3.12
    } else {
        & python -m venv $VenvDir
    }
    Write-Host "[OK] Created .venv" -ForegroundColor Green
} else {
    Write-Host "[SKIP] .venv already exists." -ForegroundColor Gray
}

# 4. Install Python dependencies into .venv
if (-not $SkipPipInstall) {
    $ReqFile = Join-Path $ProjectRoot "requirements.txt"
    Write-Host "[INFO] Installing/verifying Python dependencies in .venv ..." -ForegroundColor Yellow
    $UvCmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($UvCmd) {
        & uv pip install --python $VenvPython -r $ReqFile
    } else {
        & $VenvPython -m pip install --upgrade pip
        & $VenvPython -m pip install -r $ReqFile
    }
    Write-Host "[OK] Python dependencies verified." -ForegroundColor Green
}

# 5. Arduino CLI (user-local non-admin install into .tools\arduino-cli)
$LocalArduinoDir = Join-Path $ProjectRoot ".tools\arduino-cli"
$LocalArduinoExe = Join-Path $LocalArduinoDir "arduino-cli.exe"
$GlobalArduinoCli = Get-Command arduino-cli -ErrorAction SilentlyContinue

if ($GlobalArduinoCli) {
    Write-Host "[SKIP] arduino-cli already in PATH: $($GlobalArduinoCli.Source)" -ForegroundColor Gray
    $ArduinoExe = $GlobalArduinoCli.Source
} elseif (Test-Path $LocalArduinoExe) {
    Write-Host "[SKIP] Local arduino-cli already installed at $LocalArduinoExe" -ForegroundColor Gray
    $ArduinoExe = $LocalArduinoExe
} elseif ($InstallArduinoCli) {
    Write-Host "[INFO] Downloading official Arduino CLI (Windows 64-bit) into .tools\arduino-cli ..." -ForegroundColor Yellow
    New-Item -ItemType Directory -Force -Path $LocalArduinoDir | Out-Null
    $ZipPath = Join-Path $env:TEMP "arduino-cli_Windows_64bit.zip"
    $Url = "https://downloads.arduino.cc/arduino-cli/arduino-cli_latest_Windows_64bit.zip"
    Invoke-WebRequest -Uri $Url -OutFile $ZipPath -UseBasicParsing
    Expand-Archive -Path $ZipPath -DestinationPath $LocalArduinoDir -Force
    Remove-Item $ZipPath -Force -ErrorAction SilentlyContinue
    $ArduinoExe = $LocalArduinoExe
    Write-Host "[OK] Installed local arduino-cli: $(& $ArduinoExe version)" -ForegroundColor Green
} else {
    Write-Host "[INFO] arduino-cli not installed. Run with -InstallArduinoCli to install locally without admin." -ForegroundColor DarkYellow
    $ArduinoExe = $null
}

# 6. ESP32 Board Package (only if requested and arduino-cli available)
if ($InstallEsp32Core -and $ArduinoExe) {
    $CoreInstalled = (& $ArduinoExe core list 2>&1) -match "esp32:esp32"
    if ($CoreInstalled) {
        Write-Host "[SKIP] ESP32 Arduino core already installed." -ForegroundColor Gray
    } else {
        Write-Host "[INFO] Configuring Espressif ESP32 board index and installing esp32:esp32 ..." -ForegroundColor Yellow
        & $ArduinoExe config init --overwrite 2>&1 | Out-Null
        & $ArduinoExe config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
        & $ArduinoExe core update-index
        & $ArduinoExe core install esp32:esp32
        Write-Host "[OK] ESP32 core installed." -ForegroundColor Green
    }

    $RequiredLibs = @("DHT sensor library", "Adafruit Unified Sensor", "Adafruit SSD1306", "Adafruit GFX Library", "ArduinoJson")
    $InstalledLibs = (& $ArduinoExe lib list 2>&1 | Out-String)
    foreach ($lib in $RequiredLibs) {
        if ($InstalledLibs -match [regex]::Escape($lib)) {
            Write-Host "[SKIP] Arduino library already installed: $lib" -ForegroundColor Gray
        } else {
            Write-Host "[INFO] Installing Arduino library: $lib ..." -ForegroundColor Yellow
            & $ArduinoExe lib install $lib
        }
    }
}

# 7. Detect connected COM ports
Write-Host "`n[COM Port Check]" -ForegroundColor Cyan
$ports = Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPClass -eq "Ports" -or $_.Name -match "\(COM\d+\)" }
if ($ports) {
    $ports | ForEach-Object { Write-Host "  Detected: $($_.Name)" -ForegroundColor Green }
} else {
    Write-Host "  No COM ports detected yet. Plug in ESP32 when ready." -ForegroundColor DarkYellow
}

Write-Host "`nSetup finished. Run .\scripts\diagnose.ps1 anytime to verify environment." -ForegroundColor Cyan
