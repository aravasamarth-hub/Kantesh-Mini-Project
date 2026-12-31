<#
.SYNOPSIS
    Compile and upload an ESP32 sketch using local arduino-cli with COM port detection.
.EXAMPLE
    .\scripts\flash_esp32.ps1 -SketchPath firmware\component_tests\01_serial_heartbeat
    .\scripts\flash_esp32.ps1 -SketchPath firmware\main\smartroom_esp32 -CompileOnly
#>
param(
    [string]$SketchPath = "firmware\component_tests\01_serial_heartbeat",
    [string]$Port = "",
    [string]$Fqbn = "esp32:esp32:esp32",
    [switch]$CompileOnly
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$Cli = Get-Command arduino-cli -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $Cli) {
    $Cli = Join-Path $ProjectRoot ".tools\arduino-cli\arduino-cli.exe"
}
if (-not (Test-Path $Cli)) {
    throw "arduino-cli not found. Run .\scripts\setup.ps1 -InstallArduinoCli first."
}

Write-Host "[1/2] Compiling $SketchPath for $Fqbn ..." -ForegroundColor Cyan
& $Cli compile --fqbn $Fqbn $SketchPath
if ($LASTEXITCODE -ne 0) {
    throw "Compilation failed."
}
Write-Host "[OK] Compilation succeeded." -ForegroundColor Green

if ($CompileOnly) {
    return
}

if (-not $Port) {
    $ports = Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match "\(COM(\d+)\)" }
    if (-not $ports) {
        throw "No COM ports detected. Connect your ESP32 via a DATA-capable USB cable and retry."
    }
    $first = $ports | Select-Object -First 1
    if ($first.Name -match "\((COM\d+)\)") {
        $Port = $Matches[1]
    }
    Write-Host "[INFO] Auto-detected port: $Port ($($first.Name))" -ForegroundColor Yellow
}

Write-Host "[2/2] Uploading to $Port ..." -ForegroundColor Cyan
& $Cli upload -p $Port --fqbn $Fqbn $SketchPath
if ($LASTEXITCODE -ne 0) {
    throw "Upload failed. Hold the ESP32 BOOT button during 'Connecting...' if needed."
}
Write-Host "[OK] Upload complete! Open Serial Monitor at 115200 baud:" -ForegroundColor Green
Write-Host "     `"$Cli`" monitor -p $Port -c baudrate=115200" -ForegroundColor Gray
