@echo off
setlocal
cd /d "%~dp0"
".\.venv\Scripts\python.exe" "scripts\jarvis_proc.py" restart --open
