<#
.SYNOPSIS
    NOVA AI (SmartRoom-AI) Environment & Hardware Diagnostic Script
.DESCRIPTION
    Safely inspects installed tools, Python virtual environment, COM ports,
    USB-to-Serial drivers, Arduino CLI / ESP32 core status, and audio devices.
#>

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  NOVA AI - SmartRoom AI Environment Diagnostics" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "Project Root: $ProjectRoot"

# 1. System Specs
$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$ramGb = [math]::Round(($os.TotalVisibleMemorySize / 1MB), 2)
Write-Host "`n[System]" -ForegroundColor Yellow
Write-Host "  OS  : $($os.Caption) (Build $($os.BuildNumber))"
Write-Host "  CPU : $($cpu.Name)"
Write-Host "  RAM : $ramGb GB"

# 2. Core Developer Tools
Write-Host "`n[Software Tools]" -ForegroundColor Yellow
function Check-Tool($label, $cmd, $arg) {
    $found = Get-Command $cmd -ErrorAction SilentlyContinue
    if ($found) {
        $ver = & $cmd $arg 2>&1 | Select-Object -First 1
        Write-Host ("  [OK]      {0,-16} : {1} ({2})" -f $label, $ver, $found.Source) -ForegroundColor Green
        return $true
    } else {
        Write-Host ("  [MISSING] {0,-16} : Not found in PATH" -f $label) -ForegroundColor Red
        return $false
    }
}

Check-Tool "Python" "python" "--version" | Out-Null
Check-Tool "uv" "uv" "--version" | Out-Null
Check-Tool "Git" "git" "--version" | Out-Null
Check-Tool "Node.js" "node" "--version" | Out-Null

# Check Arduino CLI (PATH or project .tools)
$LocalArduinoCli = Join-Path $ProjectRoot ".tools\arduino-cli\arduino-cli.exe"
$ArduinoCliCmd = Get-Command "arduino-cli" -ErrorAction SilentlyContinue
if ($ArduinoCliCmd) {
    $ver = & arduino-cli version 2>&1 | Select-Object -First 1
    Write-Host ("  [OK]      {0,-16} : {1}" -f "Arduino CLI", $ver) -ForegroundColor Green
} elseif (Test-Path $LocalArduinoCli) {
    $ver = & $LocalArduinoCli version 2>&1 | Select-Object -First 1
    Write-Host ("  [OK]      {0,-16} : {1} (local .tools)" -f "Arduino CLI", $ver) -ForegroundColor Green
} else {
    Write-Host ("  [MISSING] {0,-16} : Not found" -f "Arduino CLI") -ForegroundColor Red
}

# Check Arduino IDE
$IdePaths = @(
    "$env:LOCALAPPDATA\Programs\Arduino IDE\Arduino IDE.exe",
    "$env:ProgramFiles\Arduino IDE\Arduino IDE.exe",
    "${env:ProgramFiles(x86)}\Arduino\arduino.exe"
)
$IdeFound = $IdePaths | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($IdeFound) {
    Write-Host ("  [OK]      {0,-16} : {1}" -f "Arduino IDE", $IdeFound) -ForegroundColor Green
} else {
    Write-Host ("  [INFO]    {0,-16} : Not installed (Arduino CLI can compile/upload without IDE)" -f "Arduino IDE") -ForegroundColor DarkYellow
}

# Check ESP32 Core
$Esp32PkgPath = "$env:LOCALAPPDATA\Arduino15\packages\esp32"
if (Test-Path $Esp32PkgPath) {
    $versions = (Get-ChildItem "$Esp32PkgPath\hardware\esp32" -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name) -join ", "
    Write-Host ("  [OK]      {0,-16} : Installed ({1})" -f "ESP32 Core", $versions) -ForegroundColor Green
} else {
    Write-Host ("  [MISSING] {0,-16} : Not installed in Arduino15" -f "ESP32 Core") -ForegroundColor Red
}

# 3. Python Virtual Environment
Write-Host "`n[Python Virtual Environment]" -ForegroundColor Yellow
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $venvVer = & $VenvPython --version 2>&1
    Write-Host "  [OK] .venv found ($venvVer)" -ForegroundColor Green
    foreach ($req in @("fastapi", "uvicorn", "pyserial", "vosk", "pyttsx3", "sounddevice", "pytest")) {
        $ver = & $VenvPython -c "import importlib.metadata as m; print(m.version('$req'))" 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver) {
            Write-Host "       - $req==$ver" -ForegroundColor Gray
        } else {
            Write-Host "       - $req (MISSING)" -ForegroundColor Red
        }
    }
} else {
    Write-Host "  [MISSING] .venv not created yet." -ForegroundColor Red
}

# 4. COM Ports & USB-Serial Drivers
Write-Host "`n[Connected Serial Ports / ESP32 Detection]" -ForegroundColor Yellow
$ports = Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPClass -eq "Ports" -or $_.Name -match "\(COM\d+\)" }
if ($ports) {
    foreach ($p in $ports) {
        Write-Host "  [PORT] $($p.Name) | Status: $($p.Status) | ID: $($p.PNPDeviceID)" -ForegroundColor Green
    }
} else {
    Write-Host "  [NONE] No COM ports detected. Connect ESP32 via a DATA-capable USB cable to detect port." -ForegroundColor DarkYellow
}

Write-Host "`n[USB-Serial Driver Store Check]" -ForegroundColor Yellow
$driverOut = pnputil /enum-drivers 2>&1 | Out-String
$hasCh340 = $driverOut -match "ch341ser|wch\.cn"
$hasCp210 = $driverOut -match "silabser|Silicon Labs"
$hasFtdi  = $driverOut -match "ftdiport|FTDI"
Write-Host ("  CH340/CH341 (WCH)     : {0}" -f ($(if ($hasCh340) { "Installed" } else { "Not found" })))
Write-Host ("  CP210x (Silicon Labs) : {0}" -f ($(if ($hasCp210) { "Installed" } else { "Not found (install only if your board uses CP2102)" })))
Write-Host ("  FTDI                  : {0}" -f ($(if ($hasFtdi)  { "Installed" } else { "Not found" })))

# 5. Audio Devices
Write-Host "`n[Audio Devices]" -ForegroundColor Yellow
Get-CimInstance Win32_SoundDevice | ForEach-Object {
    Write-Host "  - $($_.Name) [$($_.Status)]"
}

Write-Host "`nDiagnostics complete." -ForegroundColor Cyan
