@echo off
setlocal
cd /d "%~dp0"
echo === JARVIS AI Verified Process & Service Status ===
".\.venv\Scripts\python.exe" "scripts\jarvis_proc.py" status
".\.venv\Scripts\python.exe" "scripts\setup_telegram.py" --status
powershell -NoProfile -ExecutionPolicy Bypass -File ".\scripts\configure_startup.ps1" -Status
pause
