@echo off
setlocal
cd /d "%~dp0"
.\.venv\Scripts\python.exe scripts\setup_telegram.py --test
pause
